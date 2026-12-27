// Browserless behavior test: `pullsRequest` checks `routeStatus` before reporting
// `invalid_response` so a degraded HTTP 200 `plugin_error` never fires a spurious client
// failure report, while genuine malformed 200 payloads still do.

const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const repoRoot = path.resolve(__dirname, "../..");
const panelPath = path.join(repoRoot, "src/metabrowser/builtin_plugins/github/pulls-panel.js");

const perf = {
  measureAsync: (_name, fn) => fn(),
};

/**
 * @param {number} status
 * @param {unknown} payload
 */
function fakeResponse(status, payload) {
  return {
    status,
    headers: { get: () => null },
    json: async () => payload,
  };
}

async function main() {
  const { pullsRequest } = await import(pathToFileURL(panelPath).href);
  const originalFetch = globalThis.fetch;
  /** @type {Array<{route: string, status: number, payload: unknown}>} */
  const queue = [
    {
      route: "/api/plugin/github/pulls?state=open",
      status: 200,
      payload: {
        type: "plugin_error",
        plugin: "github",
        route: "pulls",
        error: "Could not load this view's data.",
        detail: "what this repository has saved is in use and was not read",
      },
    },
    {
      route: "/api/plugin/github/pulls-refresh",
      status: 200,
      payload: {
        type: "plugin_error",
        plugin: "github",
        route: "pulls-refresh",
        error: "Could not load this view's data.",
        detail: "what this repository has saved is in use and was not read",
      },
    },
    {
      route: "/api/plugin/github/pulls?state=open",
      status: 200,
      payload: { invalid: true },
    },
  ];

  globalThis.fetch = async (url) => {
    const next = queue.shift();
    assert.ok(next !== undefined, `unexpected fetch for ${String(url)}`);
    assert.equal(String(url), next.route);
    return fakeResponse(next.status, next.payload);
  };

  try {
    /** @type {Array<{subject: unknown, detail: unknown}>} */
    const failures = [];
    const reportFailure = (subject, detail) => {
      failures.push({ subject, detail });
    };

    const listDegraded = await pullsRequest(perf, "GET", "/api/plugin/github/pulls?state=open", {
      reportFailure,
    });
    assert.equal(listDegraded.status, 500);
    assert.equal(failures.length, 0, "GET pulls plugin_error must not report invalid_response");

    const refreshDegraded = await pullsRequest(perf, "POST", "/api/plugin/github/pulls-refresh", {
      body: {},
      reportFailure,
    });
    assert.equal(refreshDegraded.status, 500);
    assert.equal(
      failures.length,
      0,
      "POST pulls-refresh plugin_error must not report invalid_response",
    );

    const malformed = await pullsRequest(perf, "GET", "/api/plugin/github/pulls?state=open", {
      reportFailure,
    });
    assert.equal(malformed.status, 200);
    assert.equal(failures.length, 1, "a genuine invalid 200 still reports invalid_response");
    assert.deepEqual(failures[0].detail, {
      action: "refresh",
      scope: "github.pulls",
      code: "invalid_response",
    });

    process.stdout.write(
      JSON.stringify({
        listDegradedStatus: listDegraded.status,
        refreshDegradedStatus: refreshDegraded.status,
        malformedStatus: malformed.status,
        failureDetails: failures.map((entry) => entry.detail),
      }),
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
