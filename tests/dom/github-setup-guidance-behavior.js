const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...rest) => {
  if (String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    return;
  }
  emitWarning.call(process, warning, ...rest);
};
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { pathToFileURL } = require("node:url");
const { createClock, settleTurns: settle } = require("./github-refresh-recorded-server.js");
const { FakeElement } = require("./pulls-test-dom.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const root = path.resolve(__dirname, "../..");
const fixture = (name) =>
  JSON.parse(fs.readFileSync(path.join(root, "tests/fixtures", name), "utf8"));
// What a notice's button says for each policy action that offers one.
const OFFERS = { retry: "Retry", reset_data: "Reset saved data" };
const files = fixture("github-pull-files-responses.json");
const pages = fixture("github-pull-page-responses.json");
for (const answer of Object.values(pages)) {
  for (const envelope of [answer.body, answer.body?.pull]) {
    for (const field of ["record", "status", "readiness", "checks"]) {
      const holder = envelope?.[field]?.same_as;
      if (holder !== undefined) {
        // Anything kept beside the name, a status's own time, is this answer's.
        const { same_as: _held, ...own } = envelope[field];
        envelope[field] = { ...pages[holder].body[field], ...own };
      }
    }
  }
}
const routes = { atob, btoa, TextDecoder, TextEncoder, Uint8Array };
routes.window = routes;
for (const name of ["navigation.js", "git-path.js"]) {
  vm.runInNewContext(
    fs.readFileSync(path.join(root, "src/metabrowser/static", name), "utf8"),
    routes,
  );
}
const { liveUpdateSdk } = require("./changed-files-tree-fixture.js");
globalThis.window = {
  MetabrowserGitPath: routes.MetabrowserGitPath,
  MetabrowserNavigationRoute: routes.MetabrowserNavigationRoute,
  metabrowser: liveUpdateSdk(),
};
(async () => {
  const load = (name) =>
    import(pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github", name)).href);
  const [catalog, page, tree, issuePage, pullCommits, issuesPanel] = await Promise.all(
    [
      "pulls-panel.js",
      "pull-page.js",
      "pull-files-tree.js",
      "issue-page.js",
      "pull-commits-view.js",
      "issues-panel.js",
    ].map(load),
  );
  // One fixed sentence per outcome on all three surfaces, whatever the job's message said:
  // that stays in `last_refresh.message` for agents (docs/design-system-messages.md).
  for (const [state, help, said] of [
    ["gh_missing", "install", "GitHub CLI is not installed."],
    ["gh_too_old", "update", "GitHub CLI needs an update."],
    ["not_logged_in", null, "Run gh auth login --hostname github.com to sign in to GitHub."],
  ]) {
    const envelope = files[`failed ${state}`];
    assert.equal(envelope.last_refresh.outcome, state);
    for (const last of [envelope.last_refresh, { ...envelope.last_refresh, message: null }]) {
      const supplied = { ...envelope, last_refresh: last };
      const catalogFailure = catalog.refreshFailure(supplied);
      const fileFailure = tree.fileListFailure(
        supplied,
        String,
        Date.parse("2026-09-17T12:00:30Z"),
      );
      const detail = page.describePull(
        { ...pages.current.body, last_refresh: last },
        {
          number: 7,
          tab: "",
          nowMs: Date.parse("2026-09-17T12:00:30Z"),
        },
      );
      assert.equal(catalogFailure.help, help);
      assert.equal(catalogFailure.text, said);
      assert.equal(fileFailure.retry, true);
      assert.equal(fileFailure.help, help);
      assert.equal(fileFailure.text, said);
      assert.equal(detail.failureHelp, help ?? undefined);
      assert.equal(detail.failure, said);
      if (last.message !== null) {
        for (const text of [catalogFailure.text, fileFailure.text, detail.failure]) {
          assert(!text.includes(last.message), "the job's message stays in the envelope");
        }
      }
      assert(detail.pull !== null, "setup failures must retain the cached PR");
      assert.equal(detail.canRefresh, true);
    }
  }
  const refused = "gh's github.com credentials were refused; run gh auth login";
  const rejected = catalog.refreshFailure({
    ...files["failed not_logged_in"],
    last_refresh: { ...files["failed not_logged_in"].last_refresh, message: refused },
  });
  assert.equal(rejected.text, "Run gh auth login --hostname github.com to sign in to GitHub.");
  for (const state of ["network_error", "not_found_or_private", "rate_limited"]) {
    const supplied = files[`failed ${state}`];
    const notice = catalog.refreshFailure(supplied);
    assert.equal(
      notice.help,
      null,
      "permission/network/rate failures must not become installation failures",
    );
    assert(!notice.text.includes("Install"));
  }
  const [repoPulse, contributors, activityModel] = await Promise.all(
    ["repo-pulse-panel.js", "contributors-model.js", "activity-model.js"].map(
      (name) =>
        import(pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/folder", name)).href),
    ),
  );
  // Cross-surface error-contract matrix: every canonical outcome in REFRESH_OUTCOME_POLICIES × 5 UI surfaces.
  const RAW_SECRET = "SECRET_RAW_SERVER_DETAIL";
  const mb = globalThis.window.metabrowser;
  const MATRIX_OUTCOMES = Object.keys(mb.REFRESH_OUTCOME_POLICIES);
  assert(MATRIX_OUTCOMES.length >= 20, `expected full policy map, got ${MATRIX_OUTCOMES.length}`);
  const stampAt = "2026-09-17T12:01:01Z";
  const resetAt = "2026-09-17T13:00:00Z";
  // Each surface says when the limit lifts as the reader's clock does, en-US in UTC here
  // (`tests/dom/sdk-sandbox.js`), and never prints the stamp itself.
  const saysLift = (text) =>
    String(text).includes("Next attempt after ") &&
    String(text).includes("1:00 PM") &&
    !String(text).includes(resetAt);
  for (const outcome of MATRIX_OUTCOMES) {
    const policy = mb.REFRESH_OUTCOME_POLICIES[outcome];
    assert(policy !== undefined, `missing policy for ${outcome}`);
    assert.equal(mb.shouldPauseRefreshWatch(outcome), policy.autoPause, `autoPause for ${outcome}`);
    const last = {
      outcome,
      message: RAW_SECRET,
      reset_at: outcome === "rate_limited" ? resetAt : null,
      at: stampAt,
    };
    const expectedHelp =
      policy.action === "install_gh"
        ? "install"
        : policy.action === "update_gh"
          ? "update"
          : undefined;
    assert.equal(mb.setupHelp(outcome), expectedHelp, `setupHelp for ${outcome}`);
    const listEnv = {
      state: "current",
      reason: null,
      source: "https://github.com/octo/demo",
      list: "all",
      fetched_at: "2026-09-17T12:00:00Z",
      reader: "gh:octo",
      fresh_for_s: 60,
      refreshing: false,
      last_refresh: last,
      fetched: 1,
      complete: true,
      truncated: false,
      total: 1,
      repository_total: 1,
      filter_totals: { all: 1, open: 1, closed: 0 },
      catalog_fetched: 1,
      generation: "g1",
      count_at: "2026-09-17T12:00:00Z",
      limit: 100,
      next_after: null,
      rows: [],
    };
    const panelModel = catalog.describePulls(listEnv, {
      filter: "all",
      rows: [],
      rowsVersion: 1,
      nowMs: Date.parse("2026-09-17T12:01:30Z"),
      formatCount: String,
      more: false,
      error: null,
    });
    const isAmbient = catalog.AMBIENT_PULLS_OUTCOMES.has(outcome);
    assert.equal(
      panelModel.connection.failureAt,
      stampAt,
      `pulls-panel connection.failureAt for ${outcome}`,
    );
    assert(
      !panelModel.connection.text.includes(RAW_SECRET),
      `pulls-panel leaked raw msg: ${outcome}`,
    );
    const panelHealth = catalog.describePullsHealth(panelModel, listEnv);
    assert.notEqual(panelHealth.level, "online", `pulls-panel health degraded for ${outcome}`);
    assert(!panelHealth.summary.includes(RAW_SECRET), `pulls-panel health leaked raw: ${outcome}`);
    if (isAmbient) {
      // Tier 1: ambient connectivity/rate-limit issues are suppressed inline over cached rows.
      assert.equal(
        panelModel.operation,
        null,
        `pulls-panel must suppress inline operation over cached rows for ${outcome}`,
      );
      // Tier 2: when no rows are cached yet, the inline operational notice still renders.
      const emptyModel = catalog.describePulls(
        { ...listEnv, state: "absent", fetched: 0, complete: false, total: null },
        {
          filter: "all",
          rows: [],
          rowsVersion: 1,
          nowMs: Date.parse("2026-09-17T12:01:30Z"),
          formatCount: String,
          more: false,
          error: null,
        },
      );
      assert(emptyModel.operation !== null, `pulls-panel empty-list operation for ${outcome}`);
      assert.equal(
        emptyModel.operation.details,
        null,
        `pulls-panel omits inline Details: ${outcome}`,
      );
      if (outcome === "rate_limited") {
        assert(
          saysLift(panelHealth.summary) && saysLift(emptyModel.operation.text),
          `pulls-panel must say when a rate limit lifts, got: ${panelHealth.summary}`,
        );
      }
    } else {
      assert(panelModel.operation !== null, `pulls-panel missing operation for ${outcome}`);
      assert.equal(
        panelModel.operation.details,
        null,
        `pulls-panel omits inline Details for ${outcome}`,
      );
      assert(
        !panelModel.operation.text.includes(RAW_SECRET),
        `pulls-panel leaked raw msg: ${outcome}`,
      );
    }
    if (policy.action === "reset_data") {
      assert.deepEqual(
        panelModel.operation.action,
        { kind: "activate", label: "Reset saved data", disabled: false },
        `pulls-panel reset action for ${outcome}`,
      );
      assert.equal(
        panelModel.connection.action,
        "reset_data",
        `pulls-panel conn action: ${outcome}`,
      );
    }

    const fileFailure = tree.fileListFailure(
      { ...files["failed network_error"], last_refresh: last },
      String,
      Date.parse("2026-09-17T12:00:30Z"),
    );
    assert(fileFailure !== null, `pull-files-tree missing failure for ${outcome}`);
    assert.equal(fileFailure.help, expectedHelp ?? null, `pull-files-tree help for ${outcome}`);
    assert(!fileFailure.text.includes(RAW_SECRET), `pull-files-tree leaked raw msg: ${outcome}`);
    if (outcome === "rate_limited") {
      assert(
        saysLift(fileFailure.text),
        `pull-files-tree must say when a rate limit lifts, got: ${fileFailure.text}`,
      );
    }

    const detail = page.describePull(
      { ...pages.current.body, last_refresh: last },
      { number: 7, tab: "", nowMs: Date.parse("2026-09-17T12:00:30Z") },
    );
    assert(detail.pull !== null, `pull-page must retain cached PR for ${outcome}`);
    assert.equal(detail.failureHelp, expectedHelp, `pull-page help for ${outcome}`);
    assert(!String(detail.failure).includes(RAW_SECRET), `pull-page leaked raw msg: ${outcome}`);
    if (outcome === "rate_limited") {
      assert(
        saysLift(detail.failure),
        `pull-page must say when a rate limit lifts, got: ${detail.failure}`,
      );
    }
    assert.equal(
      detail.failureAction,
      policy.action === "reset_data" ? "reset_data" : undefined,
      `pull-page failureAction for ${outcome}`,
    );

    const metaSnap = {
      state: "absent",
      reason: outcome,
      refreshing: false,
      last_refresh: last,
    };
    const pulseDesc = repoPulse.describeRepoPulse(
      { is_repo: true, default_branch: "main", counts: { branches: 1, tags: 0 }, commits: [] },
      metaSnap,
      null,
      { isGithub: true, formatInteger: String },
    );
    assert.equal(
      pulseDesc.metadataStatus.showNotice,
      policy.noticeVisible,
      `repo-pulse showNotice for ${outcome}`,
    );
    if (policy.noticeVisible) {
      assert.equal(
        pulseDesc.metadataStatus.severity,
        policy.severity,
        `repo-pulse severity for ${outcome}`,
      );
      assert(
        !String(pulseDesc.metadataStatus.noticeText).includes(RAW_SECRET),
        `repo-pulse leaked raw msg: ${outcome}`,
      );
      assert.equal(
        pulseDesc.metadataStatus.actionLabel,
        OFFERS[policy.action] ?? null,
        `repo-pulse actionLabel for ${outcome}`,
      );
      if (outcome === "rate_limited") {
        assert(
          saysLift(pulseDesc.metadataStatus.noticeText),
          `repo-pulse must say when a rate limit lifts, got: ${pulseDesc.metadataStatus.noticeText}`,
        );
      }
    }

    const contribDesc = contributors.describeContributorsView(
      {
        state: "ready",
        scope: "default",
        window: "all",
        default_branch: "main",
        rows: [],
        totals: {
          contributors_total: 0,
          contributors_matching: 0,
          commits_default: 0,
          commits_all: 0,
        },
        complete: true,
        next_after: null,
      },
      metaSnap,
      {},
      { isGithub: true },
    );
    assert.equal(
      contribDesc.githubNotice.show,
      policy.noticeVisible,
      `contributors showNotice for ${outcome}`,
    );
    if (policy.noticeVisible) {
      assert.equal(
        contribDesc.githubNotice.severity,
        policy.severity,
        `contributors severity for ${outcome}`,
      );
      assert(
        !String(contribDesc.githubNotice.message).includes(RAW_SECRET),
        `contributors leaked raw msg: ${outcome}`,
      );
      assert.equal(
        contribDesc.githubNotice.actionLabel,
        OFFERS[policy.action] ?? null,
        `contributors actionLabel for ${outcome}`,
      );
      if (outcome === "rate_limited") {
        assert(
          saysLift(contribDesc.githubNotice.message),
          `contributors must say when a rate limit lifts, got: ${contribDesc.githubNotice.message}`,
        );
      }
    }
  }
  // Stale-standing pass: cached metadata survives cache compatibility failures with visible notices.
  for (const outcome of ["newer_cache", "unknown_cache", "cache_unwritable"]) {
    const policy = mb.REFRESH_OUTCOME_POLICIES[outcome];
    const staleSnap = {
      state: "stale",
      reason: outcome,
      refreshing: false,
      last_refresh: { outcome, message: RAW_SECRET, reset_at: null, at: stampAt },
    };
    const pulseStale = repoPulse.describeRepoPulse(
      { is_repo: true, default_branch: "main", counts: { branches: 1, tags: 0 }, commits: [] },
      staleSnap,
      null,
      { isGithub: true, formatInteger: String },
    );
    assert.equal(pulseStale.metadataStatus.showNotice, true, `stale repo-pulse notice ${outcome}`);
    assert.equal(
      pulseStale.metadataStatus.severity,
      policy.severity,
      `stale repo-pulse severity ${outcome}`,
    );
    assert.equal(
      pulseStale.metadataStatus.actionLabel,
      OFFERS[policy.action] ?? null,
      `stale repo-pulse action ${outcome}`,
    );
    assert(!String(pulseStale.metadataStatus.noticeText).includes(RAW_SECRET));
    const contribStale = contributors.describeContributorsView(
      {
        state: "ready",
        scope: "default",
        window: "all",
        default_branch: "main",
        rows: [],
        totals: {
          contributors_total: 0,
          contributors_matching: 0,
          commits_default: 0,
          commits_all: 0,
        },
        complete: true,
        next_after: null,
      },
      staleSnap,
      {},
      { isGithub: true },
    );
    assert.equal(contribStale.githubNotice.show, true, `stale contributors notice ${outcome}`);
    assert.equal(
      contribStale.githubNotice.severity,
      policy.severity,
      `stale contributors severity ${outcome}`,
    );
    assert.equal(
      contribStale.githubNotice.actionLabel,
      OFFERS[policy.action] ?? null,
      `stale contributors action ${outcome}`,
    );
    assert(!String(contribStale.githubNotice.message).includes(RAW_SECRET));
  }

  // ── Phase 1 setup state fixes & enriched POST /api/plugin/github/status guidance ──
  // 1. activity-model.js: calm local-Git-only copy for all 3 gh setup outcomes.
  for (const [outcome, expected] of [
    ["gh_missing", "Local Git only — install gh for PR and GitHub activity"],
    ["gh_too_old", "Local Git only — update gh for PR and GitHub activity"],
    ["not_logged_in", "Local Git only — sign in with gh for PR and GitHub activity"],
  ]) {
    const desc = activityModel.describeActivityView(
      {
        is_repo: true,
        rows: [],
        counts_by_kind: {},
        sources: [
          { id: "commits", state: "ready" },
          { id: "refs", state: "ready" },
          { id: "github-activity", state: "failed", reason: outcome },
        ],
      },
      { state: "absent", reason: outcome, last_refresh: { outcome } },
      { window: "all", scope: "default", kindGroup: "all", actorFilter: null, rawMode: false },
      { isGithub: true },
    );
    assert.equal(desc.feed.coverageSummary, expected, `activity coverageSummary for ${outcome}`);
  }

  // 2. issue-page.js: gh_too_old is terminal on absent issue (no infinite auto-POST loop).
  {
    const clock = createClock({ settled: settle });
    let refreshPosts = 0;
    let lastModel = null;
    const envelope = {
      state: "absent",
      reason: "not_cached",
      source: "https://github.com/octo/demo",
      number: 42,
      has_issues_enabled: true,
      fetched_at: null,
      verified_at: null,
      verified_by: null,
      record_revision: null,
      fresh_for_s: 60,
      refreshing: false,
      last_refresh: { outcome: "gh_too_old", at: stampAt },
      record: null,
    };
    const controller = issuePage.createIssueController(
      {
        request: async (method) => {
          if (method === "POST") {
            refreshPosts += 1;
            return {
              status: 200,
              etag: null,
              verified: null,
              body: { refresh: "not_due", issue: envelope },
            };
          }
          return { status: 200, etag: '"e1"', verified: null, body: envelope };
        },
        schedule: (fn, ms) => clock.setTimeout(fn, ms),
        cancel: (id) => clock.clearTimeout(id),
        now: clock.now,
        isVisible: () => true,
        isOnline: () => true,
        render: (model) => {
          lastModel = model;
        },
        renderMarkdown() {},
      },
      { number: 42 },
    );
    controller.start();
    await settle();
    await clock.moveTo(clock.now() + 180_000);
    assert.equal(refreshPosts, 0, "gh_too_old on absent issue must not auto-POST issue-refresh");
    assert.equal(lastModel?.failureHelp, "update");
    assert.equal(lastModel?.canRefresh, true);
    controller.dispose();
  }

  // 3. pull-commits-view.js: gh_missing / gh_too_old / not_logged_in mapped cleanly.
  for (const [outcome, pattern] of [
    ["gh_missing", /Install.*GitHub CLI/i],
    ["gh_too_old", /Update.*GitHub CLI/i],
    ["not_logged_in", /Sign in.*GitHub CLI/i],
  ]) {
    const commitsDesc = pullCommits.describePullCommitsView(
      {
        source: "https://github.com/octo/demo",
        number: 7,
        state: "absent",
        reason: null,
        commit_source: null,
        head: null,
        base: null,
        base_ref: null,
        fetched_at: null,
        reader: null,
        complete: false,
        capped: false,
        truncated: false,
        total: 0,
        refreshing: false,
        last_refresh: { outcome, at: stampAt },
        comparison_available: false,
        head_checks: null,
        commits: [],
      },
      "",
    );
    assert.match(commitsDesc.noticeText ?? "", pattern, `pull-commits notice for ${outcome}`);
    assert.equal(commitsDesc.canRetry, true);
  }

  // 4. pulls-panel.js & issues-panel.js: calm local-checkout health for optional gh setup vs
  //    mirror degraded vs real network/rate-limit errors, plus issues-panel connection.outcome,
  //    canRefresh (`Retry`), and `"github-issues"` health provider registration.
  for (const outcome of ["gh_missing", "gh_too_old", "not_logged_in"]) {
    const pullsEnv = {
      state: "absent",
      reason: "not_cached",
      source: "https://github.com/octo/demo",
      list: "open",
      fetched_at: null,
      reader: null,
      fresh_for_s: 30,
      refreshing: false,
      last_refresh: { outcome, message: null, reset_at: null, at: stampAt },
      fetched: 0,
      complete: false,
      truncated: false,
      total: null,
      repository_total: null,
      filter_totals: null,
      catalog_fetched: 0,
      generation: null,
      count_at: null,
      limit: 100,
      next_after: null,
      rows: [],
    };
    const checkoutPulls = catalog.describePulls(pullsEnv, {
      filter: "open",
      rows: [],
      rowsVersion: 1,
      nowMs: Date.parse("2026-09-17T12:01:30Z"),
      formatCount: String,
      more: false,
      error: null,
      checkout: true,
    });
    assert.equal(checkoutPulls.operation?.setupOutcome, outcome);
    const checkoutHealth = catalog.describePullsHealth(checkoutPulls, pullsEnv);
    assert.equal(checkoutHealth.level, "online", `checkout pulls health calm for ${outcome}`);
    assert.equal(checkoutHealth.dependsOnRemote, false);
    assert.equal(
      catalog.describePullsHealth(checkoutPulls, pullsEnv, { checkout: false }).level,
      "degraded",
    );

    const clock = createClock({ settled: settle });
    const issuesEnv = {
      state: "absent",
      reason: "not_cached",
      source: "https://github.com/octo/demo",
      has_issues_enabled: true,
      refreshing: false,
      fresh_for_s: 60,
      last_refresh: { outcome, at: stampAt },
      rows: [],
    };
    const issuesCtrl = issuesPanel.createIssuesController(
      {
        request: async (method) => ({
          status: 200,
          etag: '"e1"',
          body: method === "POST" ? { refresh: "not_due", issues: issuesEnv } : issuesEnv,
        }),
        schedule: (fn, ms) => clock.setTimeout(fn, ms),
        cancel: (id) => clock.clearTimeout(id),
        now: clock.now,
        isVisible: () => true,
        isOnline: () => true,
      },
      { checkout: true },
    );
    issuesCtrl.start({ shown: true });
    await settle();
    const m = issuesCtrl.model();
    assert.equal(m.connection?.outcome, outcome, `issues connection.outcome for ${outcome}`);
    assert.equal(m.connection?.canRefresh, true, `issues canRefresh for ${outcome}`);
    assert.equal(
      m.operation?.setupOutcome,
      outcome,
      `issues operation.setupOutcome for ${outcome}`,
    );
    if (outcome === "not_logged_in") {
      assert.equal(m.operation?.action?.kind, "activate");
      assert.equal(m.operation?.action?.label, "Retry");
      assert.equal(m.operation?.action?.disabled, false);
    }
    assert.equal(issuesCtrl.health().id, "github-issues");
    assert.equal(issuesCtrl.health().level, "online");
    assert.equal(issuesPanel.describeIssuesHealth(m, { checkout: false }).level, "degraded");
    issuesCtrl.dispose();
  }
  for (const [outcome, expectedLevel] of [
    ["network_error", "offline"],
    ["rate_limited", "degraded"],
    ["github_unavailable", "degraded"],
  ]) {
    const pullsEnv = {
      state: "absent",
      reason: "not_cached",
      source: "https://github.com/octo/demo",
      list: "open",
      fetched_at: null,
      reader: null,
      fresh_for_s: 30,
      refreshing: false,
      last_refresh: { outcome, message: null, reset_at: null, at: stampAt },
      fetched: 0,
      complete: false,
      truncated: false,
      total: null,
      repository_total: null,
      filter_totals: null,
      catalog_fetched: 0,
      generation: null,
      count_at: null,
      limit: 100,
      next_after: null,
      rows: [],
    };
    const model = catalog.describePulls(pullsEnv, {
      filter: "open",
      rows: [],
      rowsVersion: 1,
      nowMs: Date.parse("2026-09-17T12:01:30Z"),
      formatCount: String,
      more: false,
      error: null,
      checkout: true,
    });
    assert.equal(catalog.describePullsHealth(model, pullsEnv).level, expectedLevel);
  }

  // 5. plugin-sdk-views.js: describeGithubSetupGuidance, single-flight POST /api/plugin/github/status,
  //    mountOperationalStatus lazy banner enrichment + fallback, and mountIssuesPanel health registration.
  {
    const doc = {
      activeElement: null,
      visibilityState: "visible",
      createElement: (tag) => new FakeElement(tag),
      addEventListener() {},
    };
    globalThis.document = doc;
    const sandbox = createSdkSandbox({ document: doc });
    globalThis.window = sandbox;
    const sdk = sandbox.metabrowser;

    const registered = new Map();
    const netEnvelope = {
      state: "absent",
      reason: "not_cached",
      source: "https://github.com/octo/demo",
      has_issues_enabled: true,
      refreshing: false,
      fresh_for_s: 60,
      last_refresh: { outcome: "network_error", at: stampAt },
      rows: [],
    };
    globalThis.fetch = async (_url, init) => ({
      status: 200,
      ok: true,
      headers: { get: () => null },
      json: async () =>
        init?.method === "POST" ? { refresh: "not_due", issues: netEnvelope } : netEnvelope,
    });
    const mounted = issuesPanel.mountIssuesPanel(
      new FakeElement("div"),
      {
        issuesNav: {
          filter: "open",
          current: null,
          shown: true,
          checkout: true,
          toolbar: null,
          metadata: new FakeElement("div"),
          operationalStatus: new FakeElement("div"),
          refreshParts: { provide: () => () => {} },
          scrollRoot: null,
          open() {},
          filterChanged() {},
          onIssuesDisabled() {},
        },
      },
      {
        ...sdk,
        mountInfiniteScrollSentinel: () => ({ sync() {}, dispose() {} }),
        objects: {
          ...sdk.objects,
          registerHealthProvider(partId, fn) {
            registered.set(partId, fn);
            return () => {
              if (registered.get(partId) === fn) {
                registered.delete(partId);
              }
            };
          },
        },
      },
    );
    await settle();
    assert.equal(registered.has("github-issues"), true);
    assert.equal(registered.get("github-issues")().level, "offline");
    mounted.dispose();
    assert.equal(registered.has("github-issues"), false);

    // describeGithubSetupGuidance across gh_missing (macOS app), gh_too_old, refused GH_TOKEN, missing_scope.
    const missingMac = sdk.describeGithubSetupGuidance(
      "gh_missing",
      {
        state: "gh_missing",
        gh_version: null,
        gh_minimum: "2.81.0",
        account: null,
        token_source: null,
        fix: "brew install gh",
        remedy: {
          text: "Install GitHub CLI.",
          command: "brew install gh",
          url: "https://cli.github.com/",
        },
      },
      { inMacosApp: true },
    );
    assert.equal(missingMac.command, "brew install gh");
    assert.equal(missingMac.url, "https://cli.github.com/");
    assert.match(missingMac.reassurance, /Local files and Git work fine/i);
    assert.match(missingMac.doctorHint, /Help → Check Setup…/);
    assert.match(missingMac.doctorHint, /metab doctor/);

    const envRefused = sdk.describeGithubSetupGuidance(
      "not_logged_in",
      {
        state: "not_logged_in",
        gh_version: "2.98.0",
        gh_minimum: "2.81.0",
        account: null,
        token_source: "GH_TOKEN",
        fix: "replace the token in GH_TOKEN, or unset it and run gh auth login --hostname github.com",
        remedy: {
          text: "Replace the token in GH_TOKEN, or unset it and run gh auth login --hostname github.com.",
          command: null,
          url: null,
        },
      },
      { inMacosApp: false },
    );
    assert.match(envRefused.summary, /GH_TOKEN/);
    assert.equal(envRefused.command, null);

    const missingScope = sdk.describeGithubSetupGuidance(
      "not_logged_in",
      {
        state: "missing_scope",
        gh_version: "2.98.0",
        gh_minimum: "2.81.0",
        account: "octocat",
        token_source: "keyring",
        fix: "gh auth refresh --hostname github.com --scopes repo",
        remedy: {
          text: "Give gh's token the repo scope.",
          command: "gh auth refresh --hostname github.com --scopes repo",
          url: null,
        },
      },
      { inMacosApp: false },
    );
    assert.match(missingScope.summary, /repo scope/);
    assert.equal(missingScope.command, "gh auth refresh --hostname github.com --scopes repo");

    // Single-flight POST /api/plugin/github/status + lazy DOM enrichment + safe fallback.
    sdk.forgetGithubSetupStatus();
    let statusCalls = 0;
    let resolveFetch;
    sandbox.fetch = async (url, init) => {
      assert.equal(url, "/api/plugin/github/status");
      assert.equal(init.method, "POST");
      statusCalls += 1;
      return new Promise((resolve) => {
        resolveFetch = () =>
          resolve({
            ok: true,
            status: 200,
            json: async () => ({
              state: "gh_too_old",
              gh_version: "2.65.0",
              gh_minimum: "2.81.0",
              account: null,
              token_source: null,
              fix: "brew upgrade gh",
              remedy: { text: "Update GitHub CLI.", command: "brew upgrade gh", url: null },
            }),
          });
      });
    };

    const statusBar = sdk.mountOperationalStatus(new FakeElement("div"), {
      scope: "github.pulls",
      activate() {},
      restoreFocus() {},
    });
    statusBar.update({
      state: "failed",
      text: "Could not refresh the list.",
      busy: false,
      retrying: false,
      action: { kind: "activate", label: "Retry", disabled: false },
      details: null,
    });
    assert.equal(statusBar.element.childNodes.length, 4);
    assert.equal(statusCalls, 0);

    const p1 = sdk.fetchGithubSetupStatus();
    statusBar.update({
      state: "failed",
      text: "GitHub CLI needs an update.",
      busy: false,
      retrying: false,
      action: { kind: "link", label: "Update GitHub CLI", href: "https://cli.github.com/" },
      details: null,
      setupOutcome: "gh_too_old",
    });
    const p2 = sdk.fetchGithubSetupStatus();
    assert.equal(statusCalls, 1, "concurrent callers share one single-flight POST");
    assert.equal(statusBar.element.childNodes.length, 5);
    assert.match(statusBar.element.childNodes[4].textContent, /Local files and Git work fine/i);
    assert.match(statusBar.element.childNodes[4].textContent, /metab doctor/);

    resolveFetch();
    const [r1, r2] = await Promise.all([p1, p2]);
    await settle();
    assert.equal(r1?.gh_version, "2.65.0");
    assert.equal(r2?.gh_version, "2.65.0");
    const enrichedText = statusBar.element.childNodes[4].textContent;
    assert.match(enrichedText, /2\.65\.0/);
    assert.match(enrichedText, /brew upgrade gh/);
    // Command text is rendered once inside <code>, never duplicated back-to-back in summary.
    assert.equal(
      enrichedText.split("brew upgrade gh").length - 1,
      1,
      "command must not be duplicated back-to-back",
    );

    assert.equal((await sdk.fetchGithubSetupStatus())?.gh_version, "2.65.0");
    assert.equal(statusCalls, 1, "subsequent call within TTL uses cache");

    // Pre-aborted caller returns null immediately without firing fetch or clearing cache.
    const preAborted = new AbortController();
    preAborted.abort();
    assert.equal(await sdk.fetchGithubSetupStatus({ signal: preAborted.signal }), null);
    assert.equal(statusCalls, 1);

    // Single-flight abort isolation: Caller A aborting resolves A to null without poisoning Caller B.
    sdk.forgetGithubSetupStatus();
    let resolveIsolatedFetch;
    let isolatedCalls = 0;
    sandbox.fetch = async () => {
      isolatedCalls += 1;
      return new Promise((resolve) => {
        resolveIsolatedFetch = () =>
          resolve({
            ok: true,
            status: 200,
            json: async () => ({
              state: "ok",
              gh_version: "2.98.0",
              gh_minimum: "2.81.0",
              account: "octocat",
              token_source: "keyring",
              fix: null,
              remedy: null,
            }),
          });
      });
    };
    const acA = new AbortController();
    const pA = sdk.fetchGithubSetupStatus({ signal: acA.signal });
    const pB = sdk.fetchGithubSetupStatus();
    assert.equal(isolatedCalls, 1, "Caller A and Caller B share one single-flight POST");
    acA.abort();
    assert.equal(await pA, null, "aborted Caller A resolves to null immediately");
    resolveIsolatedFetch();
    assert.equal((await pB)?.state, "ok", "Caller B still receives the live status");
    assert.equal(sdk.peekGithubSetupStatus()?.state, "ok", "live status is still cached");

    statusBar.update(null);
    assert.equal(statusBar.element.childNodes.length, 4);

    // When live status resolves to `state === "ok"` on a `gh_missing` banner (whose initial
    // action was an external Install link), reveal the Retry button, hide the stale link,
    // and wire Retry to options.activate().
    let retryClicks = 0;
    const okBar = sdk.mountOperationalStatus(new FakeElement("div"), {
      scope: "github.pulls.ok",
      activate() {
        retryClicks += 1;
      },
      restoreFocus() {},
    });
    okBar.update({
      state: "failed",
      text: "GitHub CLI is not installed.",
      busy: false,
      retrying: false,
      action: { kind: "link", label: "Install GitHub CLI", href: "https://cli.github.com/" },
      details: null,
      setupOutcome: "gh_missing",
    });
    const retryBtn = okBar.element.childNodes[1];
    const installLink = okBar.element.childNodes[2];
    assert.equal(retryBtn.hidden, false, "live ok status must reveal Retry button");
    assert.equal(retryBtn.textContent, "Retry");
    assert.equal(retryBtn.getAttribute("aria-disabled"), "false");
    assert.equal(installLink.hidden, true, "live ok status must hide stale Install link");
    retryBtn.listeners.get("click")?.({ type: "click" });
    assert.equal(retryClicks, 1, "revealed Retry button triggers options.activate()");
    assert.match(
      sdk.describeGithubSetupGuidance("gh_missing", { state: "ok" }, { canRetry: false }).summary,
      /Refresh to load GitHub data/,
    );
    okBar.dispose();

    // Safe fallback when status endpoint returns HTTP 500.
    sdk.forgetGithubSetupStatus();
    sandbox.fetch = async () => ({ ok: false, status: 500, json: async () => ({}) });
    statusBar.update({
      state: "failed",
      text: "Run gh auth login --hostname github.com to sign in to GitHub.",
      busy: false,
      retrying: false,
      action: { kind: "activate", label: "Retry", disabled: false },
      details: null,
      setupOutcome: "not_logged_in",
    });
    await settle();
    assert.equal(statusBar.element.childNodes.length, 5);
    assert.match(
      statusBar.element.childNodes[4].textContent,
      /gh auth login --hostname github\.com/,
    );
    assert.equal(
      statusBar.element.childNodes[4].textContent.split("gh auth login --hostname github.com")
        .length - 1,
      1,
      "fallback sign-in command must not be duplicated back-to-back",
    );
    assert.match(statusBar.element.childNodes[4].textContent, /Local files and Git work fine/i);
    statusBar.dispose();
  }

  console.log(
    JSON.stringify({
      setupStates: 3,
      views: 3,
      surfaces: 5,
      matrixOutcomes: MATRIX_OUTCOMES.length,
      staleCacheOutcomesChecked: 3,
      nullMessageFallbacks: true,
      backendTextWithheld: true,
      cachedRecordPreserved: true,
      authUsesNormalizedGuidance: true,
      otherFailureKindsPreserved: true,
      policyParityHeld: true,
      checkoutHealthCalmForOptionalGh: true,
      issuesPanelAndGhTooOldCovered: true,
      setupBannerEnrichedFromStatus: true,
    }),
  );
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
