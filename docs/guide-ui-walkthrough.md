# Metabrowser UI Walkthrough

Open a project, find what changed, and follow it from the working files to a commit or
pull request. Use the same tabs in a web browser or the [Mac app](guide-macos-app.md).

## Open a Project

From a terminal, run `metab serve .` in a repository or folder.
In the Mac app, choose **File > Open Folder…**. For a repository you have yet to clone,
open its GitHub URL with `metab open URL` or use **File > Open URL…**. See
[Installation](guide-installation.md) if you need the CLI or GitHub access.

The navigation pane starts on **Files**. **Commits** is available at a Git repository
root, and **Pulls** appears for eligible GitHub repositories.
Hold **Shift** to see the shortcuts beside their controls.
Press `?` for the full list.

## Files

Select the root folder.
**Overview** shows recursive totals by file type and renders the folder README when it
has one. Choose **Treemap** to compare folders by total file sizes or file count, or use
**Filters > Modified within** to enter the Recent view and find what changed as an agent
worked. When the in-progress **Code Analysis** plugin is enabled and
[`fdu`](guide-installation.md#code-analysis-setup-fdu) is installed on `PATH`, **Code**
(`E`) shows measured code, comment, and blank lines with analysis coverage.
Compare languages in the table and use the bars to see where the code lives.
**Other paths** includes files in the selected folder itself and subfolders outside the
list. **Show ignored** includes files matched by `.gitignore`. Git metadata under `.git`
stays out of the counts in either mode.
Expand **Diagnostics** to inspect analysis details, and use **Refresh** to update the
report after files change.
If a report fails, select **Retry** in the view.

Open a Markdown report and follow a link to its data or logs.
Switch to **Source** to check the exact text.
For JSON or YAML, use **Values** for fields and records or **Tree** for the nesting.
Tables open CSV, SQLite, and recognized
[SoftSchema](https://github.com/jlevy/softschema) collections.
The tree and summaries follow changes on disk.
See the [Files reference](reference-files.md) for which open views update automatically.

Use **Quick Search** to find a file by name.
If you open a folder containing a supported agent home, **Agents** and **Sessions** let
you find a run and read its events.
See the [Agents plugin reference](reference-plugin-agents.md).

![Files shows a repository tree beside a rendered Markdown document](../images/screenshot-files.jpg)

## Commits

Switch to **Commits** and select a commit in the history.
The page shows its message and changed files.
Open a changed file to read the diff.
To read the file on another branch or tag, press `W`, select the revision, and return to
**Files**. See the [Git History reference](reference-git-history.md) for how the
selected source changes what appears in both tabs.

![Commits shows repository history beside a selected commit’s changes](../images/screenshot-commits.jpg)

## Pulls

If you pinned a local checkout, choose **Working tree** to bring back the **Pulls** tab.

On a GitHub repository, switch to **Pulls** and open a pull request, or open its URL
directly. Use **Conversation** for the discussion, **Changes** for the diff, and
**Checks** for GitHub’s results.
**Docs** gives changed documents a reading view.
When the author or an agent supplies a **Guided Review** (`R`), the pull request opens
directly on it: follow its ordered steps to read narrative notes paired with real diff
excerpts, rendered documents, and links to **Changes**
([Guided Pull Requests](spec-guided-pull-requests.md)).

For a stack, choose **Stack Overview** to read the combined change (or the stack’s own
**Guided Review**, when one is present).
Open a member to see that pull request’s own comparison and discussion.
The [GitHub plugin reference](reference-plugin-github.md#stack-comparisons) explains
what the overview includes when a lower branch has advanced.

![A pull request open on its Conversation tab](../images/screenshot-pull-request.jpg)

An agent can open any of these views for you.
See [Working With Agents](guide-working-with-agents.md) for examples, or use the
[Keyboard Shortcuts reference](reference-keyboard-shortcuts.md) to navigate without
leaving the keyboard.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
