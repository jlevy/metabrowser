// What each folder surface says while the server holds its GitHub ask back: the Pulse
// panel (`describeRepoPulse`), Pulse (`describePulseView`), Activity
// (`describeActivityView`), and Contributors (`describeContributorsView`), each run
// browserlessly against the production model with the real SDK.
//
// Every hold an envelope can name (`REFRESH_HOLD_TEXT` and a rate limit) meets each
// surface with nothing saved and with saved data on screen, stale or current. A paused
// background update with data on screen is normal operation, so it says nothing; a hold
// only explains data that is missing. The Pulls list (`describePulls`), whose envelope
// names only a rate limit, meets that one. The Contributors tab's rows meet every hold
// with no account answered and with one. `tests/test_refresh_hold_notices.py` holds the
// printed matrix to that.
//
//   node tests/dom/refresh-hold-notices-behavior.js
const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...rest) => {
  if (String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    return;
  }
  emitWarning.call(process, warning, ...rest);
};
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const root = path.resolve(__dirname, "../..");
const RETRY_AT = "2026-12-20T16:00:00Z";
// The clock every surface is asked on: the hold's own day, an hour before it lifts, so a
// surface that read another clock would name the date as well as the time.
const NOW_MS = Date.parse("2026-12-20T15:00:00Z");
const LAST_SUCCESS = {
  outcome: "succeeded",
  message: null,
  reset_at: null,
  at: "2026-12-20T15:00:00Z",
};

/**
 * The envelope fields the server sends with *hold*: a rate limit follows the ask GitHub
 * refused, a backoff follows a failed one, and a budget floor or the hourly ceiling
 * follows the last success when there is saved data and nothing when there is none.
 */
function heldFields(reason, hasData) {
  const hold = { reason, retry_at: reason === "self_ceiling" ? null : RETRY_AT };
  const failure =
    reason === "rate_limit"
      ? { outcome: "rate_limited", message: null, reset_at: RETRY_AT, at: LAST_SUCCESS.at }
      : reason === "backoff"
        ? { outcome: "network_error", message: null, reset_at: null, at: LAST_SUCCESS.at }
        : null;
  return {
    reason: hasData ? null : "not_cached",
    refreshing: false,
    last_refresh: failure ?? (hasData ? LAST_SUCCESS : null),
    hold,
  };
}

function said(notice) {
  return { show: notice.show === true, message: notice.show ? notice.message : null };
}

(async () => {
  const sandbox = createSdkSandbox({
    METABROWSER_REPOSITORY_CONTEXT: {
      provider: "github",
      host: "github.com",
      owner: "octo",
      name: "demo",
      served_prefix: "",
    },
  });
  globalThis.window = sandbox;
  const mb = sandbox.metabrowser;
  const load = (name) =>
    import(pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/folder", name)).href);
  const [panel, pulse, activity, contributors] = await Promise.all(
    ["repo-pulse-panel.js", "pulse-model.js", "activity-model.js", "contributors-model.js"].map(
      load,
    ),
  );
  const pulls = await import(
    pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/pulls-panel.js")).href
  );

  const pulseSnapshot = {
    is_repo: true,
    scope: "default",
    window: "30d",
    default_branch: "main",
    progress: { state: "ready", commits_scanned: 1, truncated: false },
    totals: { commits_default: 1, commits_all: 1, branches: 1, tags: 0 },
    counts: { branches: 1, tags: 0 },
    commits: [],
  };
  const standing = { stars: 3, forks: 1, watchers: 1, visibility: "public" };
  const updates = {
    rows: [],
    sources: [{ id: "commits", state: "ready", covers_since: null, reason: null }],
    next_after: null,
  };
  const contributorsGit = {
    state: "ready",
    scope: "default",
    window: "all",
    default_branch: "main",
    rows: [],
    totals: { contributors_total: 0, contributors_matching: 0, commits_default: 0, commits_all: 0 },
    complete: true,
    next_after: null,
  };
  const ui = { window: "30d", scope: "default", kindGroup: "all", actorFilter: null };

  const surfaces = {
    "pulse panel": (state, fields) => {
      const metadata = {
        state,
        ...(state === "absent" ? {} : { standing, url: "https://github.com/octo/demo" }),
        ...fields,
      };
      const desc = panel.describeRepoPulse(pulseSnapshot, metadata, null, {
        isGithub: true,
        formatInteger: String,
        metadataWork: mb.refreshWork(null, metadata),
        nowMs: NOW_MS,
      });
      return {
        show: desc.metadataStatus.showNotice,
        message: desc.metadataStatus.showNotice ? desc.metadataStatus.noticeText : null,
      };
    },
    pulse: (state, fields) =>
      said(
        pulse.describePulseView(
          pulseSnapshot,
          { state, activity_items: [], event_items: [], releases: [], ...fields },
          null,
          null,
          ui,
          { isGithub: true, formatInteger: String, nowMs: NOW_MS },
        ).githubNotice,
      ),
    activity: (state, fields) =>
      said(
        activity.describeActivityView(
          updates,
          { state, activity_items: [], event_items: [], ...fields },
          ui,
          { isGithub: true, githubInFlight: false, nowMs: NOW_MS },
        ).githubNotice,
      ),
    contributors: (state, fields) =>
      said(
        contributors.describeContributorsView(
          contributorsGit,
          { state, rows: [], ...fields },
          {},
          { isGithub: true, nowMs: NOW_MS },
        ).githubNotice,
      ),
  };

  /** The Pulls list under the rate limit `heldFields` names, with *state*'s saved rows. */
  const pullsList = (state, fields) => {
    const saved = state !== "absent";
    const desc = pulls.describePulls(
      {
        state,
        reason: fields.reason,
        source: "https://github.com/octo/demo",
        list: "all",
        fetched_at: saved ? LAST_SUCCESS.at : null,
        checked_at: null,
        reader: saved ? "gh:octo-reader" : null,
        fresh_for_s: 60,
        probe_every_s: null,
        refreshing: false,
        last_refresh: fields.last_refresh,
        total: saved ? 1 : null,
        repository_total: saved ? 1 : null,
        filter_totals: saved ? { all: 1, open: 1, closed: 0 } : null,
        count_at: saved ? LAST_SUCCESS.at : null,
        catalog_fetched: saved ? 1 : 0,
        generation: saved ? "g1" : null,
        fetched: saved ? 1 : 0,
        complete: saved,
        truncated: false,
        limit: 100,
        next_after: null,
        rows: [],
      },
      {
        filter: "all",
        rows: [],
        rowsVersion: 1,
        nowMs: NOW_MS,
        formatCount: String,
        more: false,
        error: null,
      },
    );
    const text = desc.connection.text;
    return { show: text !== "", message: text === "" ? null : text };
  };

  const reasons = [...Object.keys(mb.REFRESH_HOLD_TEXT), "rate_limit"];
  const matrix = [];
  for (const reason of reasons) {
    for (const state of ["absent", "stale", "current"]) {
      const fields = heldFields(reason, state !== "absent");
      const met = { ...surfaces, ...(reason === "rate_limit" ? { "pulls list": pullsList } : {}) };
      for (const [surface, describe] of Object.entries(met)) {
        const { show, message } = describe(state, fields);
        matrix.push({
          reason,
          state,
          surface,
          show,
          message: message === null ? null : String(message).replace(/Retry$/u, ""),
          holdText: mb.refreshHoldText(fields.hold, NOW_MS),
        });
      }
    }
  }
  // The Contributors tab's GitHub data is each row's account, and a snapshot is `stale` on
  // pull request counts alone. So with rows GitHub has not answered for, a hold explains
  // them as it explains missing data, and with one answered row it says nothing.
  const answered = "1".repeat(40);
  const authorRow = (id, oid) => ({
    type: "contributor",
    id,
    title: id,
    actor: { name: id, login: null, avatar_url: null, is_bot: false, contributor_id: id },
    commits: 1,
    coauthored_commits: 0,
    share: 0.5,
    is_bot: false,
    emails_count: 1,
    sample_commit_oid: oid,
    sparkline: [],
  });
  const contributorsGitRows = {
    ...contributorsGit,
    rows: [authorRow("git:aaaaaaaaaaaa", answered), authorRow("git:bbbbbbbbbbbb", "2".repeat(40))],
    totals: { contributors_total: 2, contributors_matching: 2, commits_default: 2, commits_all: 2 },
  };
  const contributorRows = [];
  for (const reason of reasons) {
    for (const identities of ["none", "some"]) {
      const fields = heldFields(reason, true);
      const { show, message } = said(
        contributors.describeContributorsView(
          contributorsGitRows,
          {
            state: "stale",
            pulls_by_login: { someone: { open: 1, merged: 0, closed: 0, total: 1, reviews: null } },
            attributions_by_oid: identities === "some" ? { [answered]: null } : {},
            ...fields,
          },
          {},
          { isGithub: true, nowMs: NOW_MS },
        ).githubNotice,
      );
      contributorRows.push({
        reason,
        identities,
        show,
        message,
        holdText: mb.refreshHoldText(fields.hold, NOW_MS),
      });
    }
  }
  process.stdout.write(
    `${JSON.stringify({ reasons, retryAt: RETRY_AT, matrix, contributorRows }, null, 2)}\n`,
  );
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
