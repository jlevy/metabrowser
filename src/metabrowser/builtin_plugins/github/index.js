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

import { issueStateIcon } from "./issue-state.js";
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
  render(container, ctx) {
    const controller = new AbortController();
    const issuesNav = ctx.issuesNav;
    const notice = document.createElement("p");
    notice.className = "github-pulls-empty";
    container.replaceChildren(notice);
    void fetch(
      `/api/plugin/github/issues?state=${encodeURIComponent(issuesNav?.filter ?? "open")}&limit=100`,
      {
        signal: controller.signal,
      },
    )
      .then((res) => (res.ok ? res.json() : null))
      .then((body) => {
        if (controller.signal.aborted || !body || typeof body !== "object") {
          return;
        }
        if (body.has_issues_enabled === false) {
          issuesNav?.onIssuesDisabled?.();
          notice.textContent = "Issues are disabled for this repository.";
          return;
        }
        notice.textContent =
          body.reason === "not_github"
            ? "This server serves no GitHub repository."
            : Array.isArray(body.rows) && body.rows.length > 0
              ? `${body.rows.length} issues.`
              : "No issues yet.";
      })
      .catch((error) => {
        if (controller.signal.aborted) {
          return;
        }
        console.error("metabrowser github plugin: could not read issues", error);
        notice.textContent = "Could not load the issues.";
      });
    return {
      setShown() {},
      setCurrent() {},
      dispose() {
        controller.abort();
      },
    };
  },
});
