// GitHub built-in plugin.
//
// Owns three views. ("pull-request", "pull-request") is a pull request's page at
// /pull/<n> and its tab routes, which the shell mounts; pull-page.js holds it.
// ("pull-stack", "pull-stack") is a native stack's page at /stack/<n>; stack-page.js.
// ("pull-request-list", "pull-request-list") is the list of them: the shell mounts it in the
// Pulls tab, with its host, and in the pane at /pulls; pulls-panel.js holds it.
// The URL reducer, the gh credential helper, and the records are Python.
//
// It also exports `pullStateIcon` for the shell: the ref selector draws a branch's pull
// request, on its row, with the shapes and hues of the Pulls tab, and loads this plugin's
// exports to do it (`metabrowser.plugins.load`, static/source-ref-selector.js).

import { mountIssuePage } from "./issue-page.js";
import { issueStateIcon } from "./issue-state.js";
import { mountIssuesPage, registerIssueObjects } from "./issues-page.js";
import { mountIssuesPanel } from "./issues-panel.js";
import { mountPullPage } from "./pull-page.js";
import { pullStateIcon } from "./pull-state.js";
import { mountPullsPage, registerPullRequestObjects } from "./pulls-page.js";
import { mountPullsPanel } from "./pulls-panel.js";
import { mountStackPage } from "./stack-page.js";

export { issueStateIcon, pullStateIcon };

const mb = window.metabrowser;
if (!mb) {
  throw new Error("metabrowser github plugin: SDK is unavailable");
}

registerPullRequestObjects(mb);
registerIssueObjects(mb);

mb.registerView("pull-request", "pull-request", {
  render: (container, ctx) => mountPullPage(container, ctx, mb),
});

mb.registerView("pull-stack", "pull-stack", {
  render: (container, ctx) => mountStackPage(container, ctx, mb),
});

mb.registerView("pull-request-list", "pull-request-list", {
  render: (container, ctx) =>
    ctx.pullsNav === undefined
      ? mountPullsPage(container, ctx, mb)
      : mountPullsPanel(container, ctx, mb),
});

mb.registerView("issue-list", "issue-list", {
  render: (container, ctx) =>
    ctx.issuesNav === undefined
      ? mountIssuesPage(container, ctx, mb)
      : mountIssuesPanel(container, { issuesNav: ctx.issuesNav }, mb),
});

mb.registerView("issue", "issue", {
  render: (container, ctx) => mountIssuePage(container, ctx, mb),
});
