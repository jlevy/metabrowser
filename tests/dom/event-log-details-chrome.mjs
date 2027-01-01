// A Diff summary that never arrives, in headless Chrome: NO inline late banner and NO
// inline Details toggle appear on the pull request page; instead `eventReports.wait(...)`
// still reports the open wait to `/api/event-log/client`, every `/api/event-log*` request
// carries `X-Metabrowser-Client`, opening `#nav-network-btn` surfaces the live wait in the
// `#network-status-panel` Cloud Status popover, and unloading the page still delivers the
// `never_completed` `keepalive` report.
//
//   CHROME_BIN=/path/to/chrome CHROME_PROFILES=/dir/the/caller/removes \
//     KPRESS_STATIC=/dir/with/style-tokens.css \
//     node tests/dom/event-log-details-chrome.mjs
//
// The same behavior runs browserless in tests/dom/github-pull-page-mount-behavior.js
// (`eventLogDetails`), tests/dom/event-reports-session.js, and
// tests/dom/health-status-session.js. Prints one line of checks.
import fs from "node:fs";
import http from "node:http";
import { createRequire } from "node:module";
import path from "node:path";
import { launchChrome } from "./chrome-session.mjs";

const { agesFrom } = createRequire(import.meta.url)("./sdk-ref-fixture.js");

const root = path.resolve(import.meta.dirname, "../..");
const STATIC = path.join(root, "src/metabrowser/static");
const GITHUB = path.join(root, "src/metabrowser/builtin_plugins/github");
const DIFF = path.join(root, "src/metabrowser/builtin_plugins/diff");
const EVENT_LOG = path.join(root, "src/metabrowser/builtin_plugins/event_log");
const FIXTURES = path.join(root, "tests/fixtures/github-pull-page-responses.json");
const KPRESS = process.env.KPRESS_STATIC ? path.resolve(process.env.KPRESS_STATIC) : null;
// Short threshold so the Chrome session finishes quickly; server default is WAIT_LATE_MS.
const LATE_MS = 600;
const failures = [];
let checks = 0;
const check = (label, ok, detail = "") => {
  checks += 1;
  if (!ok) {
    failures.push(
      `${label}${detail ? `: ${typeof detail === "string" ? detail : JSON.stringify(detail)}` : ""}`,
    );
  }
};
const began = Date.now();
const step = (name) =>
  process.stderr.write(`${((Date.now() - began) / 1000).toFixed(1)} s ${name}\n`);

const SETTINGS = {
  log: true,
  route: "/api/event-log/client",
  header: "x-metabrowser-client",
  slow_ms: 2000,
  freeze_ms: 500,
  late_ms: LATE_MS,
  flush_ms: 200,
  max_batch: 20,
  per_minute: 30,
  long_lived: ["/api/events", "/api/tail", "/api/stream"],
  failure_window_s: 3600,
};
const SDK = [
  "request-error.js",
  "formatters.js",
  "inventory-scope.js",
  "resource-context.js",
  "view-state.js",
  "navigation.js",
  "filter-controls.js",
  "plugin-sdk.js",
  "plugin-sdk-views.js",
  "meter-primitives.js",
  "health-status.js",
];
const PAGE = `<!doctype html><html><head><meta charset="utf-8"><title>event log wait telemetry</title>
${KPRESS ? '<link rel="stylesheet" href="/kpress/css/style-tokens.css">' : ""}
<link rel="stylesheet" href="/static/styles.css">
<link rel="stylesheet" href="/github/styles.css">
<link rel="stylesheet" href="/diff/styles.css">
<link rel="stylesheet" href="/event-log/styles.css">
<script>
  window.METABROWSER_SETTINGS = { SYNTAX_HIGHLIGHT_MAX_BYTES: 524288, SYNTAX_LANGUAGE_BY_BASENAME: {}, SYNTAX_LANGUAGE_BY_EXTENSION: {}, EVENT_REPORTS: ${JSON.stringify(SETTINGS)} };
  window.MetabrowserIcons = { copy: '<svg data-icon="copy"></svg>' };
</script>
<script src="/static/changed-files-tree.js"></script>
${SDK.map((name) => `<script src="/static/${name}"></script>`).join("\n")}
</head><body>
<div class="nav-header" style="display:flex;justify-content:flex-end;padding:8px">
  <button id="nav-network-btn" class="icon-btn nav-network-btn" type="button" aria-haspopup="dialog" aria-expanded="false" aria-controls="network-status-panel" aria-label="Network and logs (online)">
    <span class="nav-network-state-dot" aria-hidden="true"></span>
    <span class="nav-network-meter" aria-hidden="true"></span>
  </button>
</div>
<div id="preview-pane" class="preview-pane" style="width: 760px"></div>
</body></html>`;

const TYPES = {
  ".css": "text/css",
  ".js": "text/javascript",
  ".json": "application/json",
  ".woff2": "font/woff2",
};
const seen = { requests: [], reports: [] };

function logMeta(count) {
  return {
    schema_version: 1,
    kinds: ["request", "job", "subprocess", "browser", "lifecycle"],
    outcomes: ["ok", "failed", "timeout", "cancelled", "never_completed"],
    edges_ms: [1.0, 10.0, 100.0, 500.0, 2000.0, 10000.0],
    bytes: 2048,
    records: count + 1,
    skipped: 0,
    spans: count + 1,
    unfinished: 1,
    started: "2026-11-19T21:41:00.000Z",
    ended: "2026-11-19T21:41:30.000Z",
    extent_ms: 30000.0,
    pids: [7007],
    continues: false,
  };
}

function liveViewAnswer(url) {
  const flatReports = seen.reports.flatMap((body) =>
    body.reports.map((report, index) => ({
      body,
      report,
      key: `7007@b${index}`,
    })),
  );
  if (url.pathname === "/api/event-log/view/errors") {
    return {
      view: "errors",
      log: logMeta(flatReports.length),
      failures: 0,
      causes: [],
      probe: null,
      unfinished: {
        total: 1,
        rows: [
          {
            type: "span",
            key: "7007:1",
            kind: "job",
            name: "checkout._pull_job",
            start_ms: 100.0,
            dur_ms: null,
            outcome: null,
            state: "open",
            client: flatReports[0]?.body.page ?? null,
            pid: 7007,
            span: 1,
            parent: null,
            attrs: {},
            elapsed_ms: 61004.0,
            children: 0,
            below: 0,
            matched: true,
          },
        ],
      },
      page_reports: {
        count: flatReports.length,
        examples: flatReports.map(({ body, report, key }) => ({
          key,
          name: `${report.type} ${report.name}`,
          outcome: report.outcome ?? report.event ?? "open",
          dur_ms: report.ms ?? 600,
          path: body.path ?? "",
          client: body.page ?? "",
          ts: "2026-11-19T21:41:30.000Z",
        })),
      },
      not_failures: {},
    };
  }
  const rows = flatReports.map(({ body, report, key }, idx) => ({
    type: "mark",
    key,
    kind: "browser",
    name: `${report.type} ${report.name}`,
    start_ms: 500 + idx * 100,
    dur_ms: report.ms ?? null,
    outcome: report.outcome ?? report.event ?? "open",
    state: "mark",
    client: body.page ?? null,
    pid: 7007,
    span: null,
    parent: null,
    attrs: { event: report.event ?? null, path: body.path ?? null },
    elapsed_ms: report.ms ?? null,
    children: 0,
    below: 0,
    matched: true,
  }));
  return {
    view: "timeline",
    log: logMeta(rows.length),
    query: { kind: [], outcome: [], name: null, client: null, cause: null, min_ms: null },
    order: "newest",
    parent: null,
    total: rows.length,
    offset: 0,
    limit: 40,
    max_limit: 1000,
    has_more: false,
    rows,
  };
}

function healthAnswer() {
  const hasLateWait = seen.reports.some((body) =>
    body.reports.some((r) => r.type === "wait" && r.event === "open"),
  );
  return {
    level: hasLateWait ? "degraded" : "online",
    mode: "mirror",
    connectivity: { state: "online", manual_offline: false, recovery_epoch: 1 },
    subsystems: [],
    activity: {
      bucket_s: 1,
      window_s: 30,
      in_flight: {
        api: hasLateWait ? 1 : 0,
        git_sync: 0,
        local: 0,
        names: hasLateWait ? ["diff-summary"] : [],
      },
      buckets: [[1, 0, 0, 1, 2048, 256]],
    },
    event_log: { state: "ready", summary: "Recording activity events." },
  };
}

function serve() {
  const server = http.createServer((request, response) => {
    const url = new URL(request.url, "http://localhost");
    if (url.pathname.startsWith("/api/")) {
      seen.requests.push({
        method: request.method,
        path: url.pathname,
        client: request.headers["x-metabrowser-client"] ?? null,
        type: request.headers["content-type"] ?? null,
      });
      if (url.pathname === SETTINGS.route && request.method === "POST") {
        let body = "";
        request.on("data", (chunk) => {
          body += chunk;
        });
        request.on("end", () => {
          seen.reports.push(JSON.parse(body));
          response.writeHead(200, { "content-type": "application/json" });
          response.end("{}");
        });
        return;
      }
      if (url.pathname === "/api/health") {
        response.writeHead(200, { "content-type": "application/json" });
        response.end(JSON.stringify(healthAnswer()));
        return;
      }
      if (url.pathname.startsWith("/api/event-log/view/")) {
        response.writeHead(200, { "content-type": "application/json" });
        response.end(JSON.stringify(liveViewAnswer(url)));
        return;
      }
      response.writeHead(304);
      response.end();
      return;
    }
    if (
      url.pathname === "/" ||
      url.pathname.startsWith("/pull/") ||
      url.pathname === "/elsewhere"
    ) {
      response.writeHead(200, { "content-type": "text/html" });
      response.end(
        url.pathname === "/elsewhere" ? "<!doctype html><title>elsewhere</title>" : PAGE,
      );
      return;
    }
    let file = null;
    if (url.pathname === "/fixtures.json") {
      file = FIXTURES;
    } else if (url.pathname.startsWith("/static/")) {
      file = path.join(STATIC, url.pathname.slice(8));
    } else if (url.pathname.startsWith("/github/")) {
      file = path.join(GITHUB, url.pathname.slice(8));
    } else if (url.pathname.startsWith("/diff/")) {
      file = path.join(DIFF, url.pathname.slice(6));
    } else if (url.pathname.startsWith("/event-log/")) {
      file = path.join(EVENT_LOG, url.pathname.slice(11));
    } else if (KPRESS && url.pathname.startsWith("/kpress/")) {
      file = path.join(KPRESS, url.pathname.slice(8));
    }
    const within = [root, KPRESS].filter(Boolean).some((dir) => file?.startsWith(dir));
    if (!file || !within || !fs.existsSync(file)) {
      response.writeHead(404);
      response.end();
      return;
    }
    response.writeHead(200, { "content-type": TYPES[path.extname(file)] ?? "text/plain" });
    fs.createReadStream(file).pipe(response);
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server)));
}

const MOUNT = `(async () => {
  const recorded = await (await fetch("/fixtures.json")).json();
  const page = await import("/github/pull-page.js");
  const body = structuredClone(recorded.current.body);
  body.comparison_route = "/never-answers";
  // Mount the production Cloud Status control with the real event-log minibrowser loader.
  window.MetabrowserNetworkStatus?.dispose?.();
  window.__networkStatus = window.MetabrowserHealthStatus.mountNetworkStatusControl({
    loadEventLogPlugin: async () => {
      const mod = await import("/event-log/event-log-views.js");
      return {
        mountLiveMinibrowser: (slot, opts) =>
          mod.createLiveMinibrowser(slot, opts, window.metabrowser),
      };
    },
  });
  const sdk = Object.create(window.metabrowser);
  Object.assign(sdk, {
    perf: { measure: (_label, work) => work(), measureAsync: (_label, work) => work() },
    ensureAsset: (name) =>
      name !== "event-reports"
        ? Promise.resolve()
        : (window.__reporterLoad ??= new Promise((resolve, reject) => {
            const script = document.createElement("script");
            script.src = "/static/event-reports.js";
            script.onload = resolve;
            script.onerror = reject;
            document.head.append(script);
          })),
    ensureKindAssets: async () => {},
    loadChangedFilesTree: async () => window.MetabrowserChangedFilesTree,
    getRegisteredView: () => ({ prefetch: () => new Promise(() => {}) }),
    ...(${agesFrom})(document, () => ({ label: "now", className: "age" })),
    formatTimestamp: (seconds) => new Date(seconds * 1000).toISOString(),
    navigation: { href: () => "/view/", async open() {} },
    sourceKind: () => "filesystem",
    icons: { toggle: "" },
  });
  const container = document.createElement("div");
  document.getElementById("preview-pane").replaceChildren(container);
  window.__handle = page.mountPullPage(
    container,
    { number: body.number, tab: "", reader: { initial: { etag: null, body }, fetchAfterMs: 600000 } },
    sdk,
  );
  return body.number;
})()`;

const READ = `(() => {
  const pane = document.getElementById("preview-pane");
  const panel = document.getElementById("network-status-panel");
  return {
    headerText: pane.querySelector(".github-pull-header")?.textContent ?? "",
    hasLateBanner: Boolean(pane.querySelector(".github-pull-summary-late")),
    hasInlineDetailsToggle: Boolean(pane.querySelector(".github-pull-details-toggle")),
    hasInlineDetailsPanel: Boolean(pane.querySelector(".event-log-details")),
    hasPendingPlaceholder: Boolean(pane.querySelector(".github-pull-summary-pending")),
    popoverOpen: Boolean(panel && !panel.hidden),
    popoverText: panel && !panel.hidden ? panel.textContent : "",
    page: window.metabrowser.eventReports?.page ?? null,
  };
})()`;

const profiles = process.env.CHROME_PROFILES;
if (!process.env.CHROME_BIN || !profiles) {
  throw new Error("CHROME_BIN and CHROME_PROFILES are required");
}
const server = await serve();
const base = `http://127.0.0.1:${server.address().port}`;
const chrome = await launchChrome(process.env.CHROME_BIN, { profiles, width: 900, height: 900 });
step("launched");
try {
  await chrome.send("Page.enable");
  await chrome.send("Page.navigate", { url: `${base}/pull/7` });
  await chrome.waitFor(
    "Boolean(window.metabrowser?.registerView && window.MetabrowserHealthStatus)",
  );
  const number = await chrome.evaluate(MOUNT);
  step("mounted");

  // Wait past LATE_MS until `wait open githubPull:diffSummary` arrives at /api/event-log/client.
  const openDeadline = Date.now() + 10000;
  const reported = () =>
    seen.reports.flatMap((body) =>
      body.reports.map((report) =>
        `${report.type} ${report.event} ${report.name} ${report.outcome ?? ""}`.trim(),
      ),
    );
  while (!reported().includes("wait open githubPull:diffSummary") && Date.now() < openDeadline) {
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
  step("wait reported");

  // (a) Past the late threshold: NO inline late banner and NO inline Details toggle or panel.
  const late = await chrome.evaluate(READ);
  check(
    "the wait was reported open at the threshold",
    reported().includes("wait open githubPull:diffSummary"),
    reported(),
  );
  check(
    "no inline late banner appears on the pull request page",
    !late.hasLateBanner && !late.headerText.includes("has not arrived after"),
    late,
  );
  check(
    "no inline Details toggle or panel appears on the pull request page",
    !late.hasInlineDetailsToggle && !late.hasInlineDetailsPanel,
    late,
  );
  check("the calm pending placeholder stays in place", late.hasPendingPlaceholder, late);

  // (d) Opening #nav-network-btn surfaces the live wait inside #network-status-panel.
  await chrome.evaluate(`document.getElementById("nav-network-btn").click()`);
  await chrome.waitFor(
    `(() => { const p = document.getElementById("network-status-panel"); return Boolean(p && !p.hidden && p.textContent.includes("githubPull:diffSummary")); })()`,
    10000,
  );
  step("popover surfaced wait");
  const withPopover = await chrome.evaluate(READ);
  check(
    "Cloud Status popover opens and surfaces the live githubPull:diffSummary wait",
    withPopover.popoverOpen && withPopover.popoverText.includes("githubPull:diffSummary"),
    withPopover.popoverText.slice(0, 300),
  );

  // (b) Every /api/event-log/view/* GET carries X-Metabrowser-Client; report POSTs are JSON.
  const page = withPopover.page;
  const tagged = seen.requests.filter(
    (request) => request.path.startsWith("/api/event-log/view/") && request.method === "GET",
  );
  check(
    "event-log minibrowser reads carry the page's X-Metabrowser-Client request IDs",
    tagged.length >= 1 && tagged.every((request) => request.client?.startsWith(`${page}-`)),
    tagged,
  );
  check(
    "each report was a same-origin JSON POST",
    seen.requests
      .filter((request) => request.path === SETTINGS.route)
      .every(
        (request) =>
          request.method === "POST" &&
          request.type === "application/json" &&
          request.client === null,
      ),
    seen.requests.filter((request) => request.path === SETTINGS.route),
  );

  // (c) Unloading the page delivers the wait's never_completed keepalive report.
  const before = seen.reports.length;
  const ended = () =>
    seen.reports
      .slice(before)
      .filter(
        (body) =>
          body.page === page &&
          body.reports.some(
            (report) =>
              report.type === "wait" &&
              report.event === "end" &&
              report.outcome === "never_completed" &&
              report.name === "githubPull:diffSummary",
          ),
      );
  await chrome.send("Page.reload", { ignoreCache: true });
  const deadline = Date.now() + 10000;
  while (ended().length === 0 && Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  step("unloaded");
  check(
    "unloading reports the wait never completed",
    ended().length > 0,
    seen.reports.slice(before),
  );
  check("from the page it left", ended()[0]?.path === `/pull/${number}`, ended()[0]);
} finally {
  await chrome.close();
  server.close();
}
if (failures.length > 0) {
  process.stderr.write(`${failures.join("\n")}\n`);
  process.exitCode = 1;
} else {
  process.stdout.write(`event log details in Chrome: ${checks} checks passed\n`);
}
