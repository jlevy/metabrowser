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
  const [catalog, page, tree] = await Promise.all(
    ["pulls-panel.js", "pull-page.js", "pull-files-tree.js"].map(load),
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
  const [repoPulse, contributors] = await Promise.all(
    ["repo-pulse-panel.js", "contributors-model.js"].map(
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
    }),
  );
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
