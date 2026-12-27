# Metabrowser System Design and Principles

As agents take on more work, one task can span hundreds of files and several layers of a
pull-request stack. People and agents need to see how the changes fit together and trace
a result to the code, data, or logs behind it.

An agent can start from a folder summary or stack comparison, find a report, and open it
for the reviewer. The reviewer can check the underlying data or diff and return to the
overview. Follow a live folder while work is underway.
Pin a revision when both participants need to return to the same evidence later.

Shorten the path from an overview to the evidence.
Load useful content first and preserve the reader’s place during updates.
A plugin for a new format should use the same navigation and share its data with the
CLI.

## System Design

A folder or repository remains the source of the work.
The inventory answers questions about the whole tree, while a file view reads the
selected artifact.
This lets the reader open a known report before the inventory finishes
and revisit its context while an agent writes nearby files.

A Git revision pins the file contents.
A pull request or stack combines revisions into a comparison and adds separately
refreshed GitHub data.
Keeping those lifetimes separate lets someone return to the same diff after the
discussion or checks change.

A selection has an address, a kind, and a data model.
The browser renders that model, the native shell hosts the same browser interface, and
the CLI exposes the data an agent needs to choose what to show.
A plugin adds the model or the view a format needs and uses the same navigation.
See [Metabrowser Concepts](metabrowser-concepts.md) and
[Metabrowser Technical Architecture](metabrowser-architecture.md).

## Where Metabrowser Fits

- **Finder** gives Mac users directory navigation, previews, and file details.
  Metabrowser adds recent changes across the whole tree, recursive size and file-type
  breakdowns, and views for structured data and Git history.
  [Apple’s Finder guide](https://support.apple.com/guide/mac-help/organize-your-files-in-the-finder-mchle9f0a1b2/mac)
- **VS Code** handles large projects and supports custom views.
  A custom editor there needs to work with VS Code’s document model and webview
  messaging API. Metabrowser plugins can register a renderer and reuse the browser’s
  navigation.
  [VS Code custom editor documentation](https://code.visualstudio.com/api/extension-guides/custom-editors)
- **Claude Code Desktop and Codex Desktop** organize work around agent sessions and show
  previews and diffs in that context.
  Metabrowser lets a reader follow an agent’s handoff into the rest of the repository,
  file tree, or dataset.
  [Claude Code overview](https://code.claude.com/docs/en/overview),
  [Codex app introduction](https://openai.com/index/introducing-the-codex-app/)
- **GitHub** hosts the conversations and checks.
  Metabrowser uses a local mirror to read a long change or a stack and links to the
  hosted record.

Joshua Levy described the original motivation this way:

> I’ve long been frustrated browsing files in Finder, VS Code, and similar tools,
> especially the Markdown, logs, code, and data that pile up while coding with agents.
> Markdown rendering is often absent or clunky; in a folder of 10,000 files I can’t see
> which are largest or newest; tailing a log or reading a large JSON, JSONL, or YAML
> file is hard; and a graphical view of a new file format seems to need a whole VS Code
> extension or Electron app.
> Metabrowser is the tool I wanted instead, and it is now my preferred way to read
> Markdown.

## Local Performance at Directory Scale

Design for trees of 100,000 files or more on local and remote filesystems.
Open known files while the inventory is still scanning.
Measure time to the first useful view and responsiveness after indexing.
For SSH, scan on the remote host and send the results to the browser.
See the [Scale Benchmark](benchmark-scale.md) and
[Remote Directories](reference-cli.md#remote-directories).

## Live Files and Statistics

Keep the file tree and summaries current while work is underway.
The server watches the filesystem, including on an SSH host.
Tables and watched logs can update in place.
Other open files pick up changes on refresh.
Keep a pinned revision fixed and show when a GitHub mirror last fetched.
See [Files and Live Updates](reference-files.md),
[Live Delivery](project/architecture/arch-live-delivery.md), and
[Mirror Acquisition and Refresh](project/architecture/arch-mirror-acquisition-and-refresh.md).

## Run Wherever the Files Are

Keep the runtime small enough to serve a folder on a laptop or a remote host.
A Python web server handles files and Git.
The HTML, CSS, and JavaScript interface uses a shared shell and separately loaded plugin
views. Keep renderer changes local to the view.
See [Architecture](metabrowser-architecture.md) and the
[Browser Shell](project/architecture/arch-browser-shell.md).

## Make the Native Mac App a Convenience

Use the optional macOS shell for native windows, recent folders, and server launches.
Share rendering, navigation, and data models with the web browser.
See [The Mac App](guide-macos-app.md) and the
[macOS App Architecture](project/architecture/arch-macos-app.md).

## Make a Folder Explain Itself

Use one inventory for recent changes, recursive counts, file sizes, and file-type
breakdowns. Recent can surface a new report buried in the tree.
Treemap can show where generated output is accumulating.
Use the session timeline alongside them to see what the agent was doing.
Link summaries to the files and events they describe, and show the scope of any filter.

See [Folder Overview and Treemap](reference-files.md#folders-overview-and-treemap),
[Filters and the Recent View](reference-files.md#filters-and-the-recent-view), and
[Agent Sessions and Logs](reference-plugin-agents.md).

## Treat Documents as Documents

Render standalone Markdown, folder READMEs, and documents in review with KPress.
Keep tables, math, Mermaid, and code legible, and make the original text accessible.
Resolve links within the source so a report can point to the data beside it.
See [Browsing Files](reference-files.md) and the [Design System](design-system.md).

## Give Any Artifact a Path to a Good View

Let plugins recognize files or directories and register views.
Use HTML and JavaScript for rendering, with Python hooks for parsing or queries.
Reuse components when the model fits, as SQLite and SoftSchema do with the table grid.
The operator chooses which plugins run.
See the [Plugin Quickstart](plugin-quickstart.md) and
[Plugin SDK Reference](plugin-sdk-reference.md).

## Make Git and GitHub Part of Browsing

Use the same file views for a working tree, a pin, and a mirror.
Identify the source and honor Git ignore rules in working-tree counts, filters, and
search. Keep a revision available for inspection while the checkout has local edits.

Show the stack’s combined change and link to each layer’s comparison.
Refresh branches and pull-request data in the mirror and identify comparisons that
reflect an earlier head.
See [Git History and Comparisons](reference-git-history.md) and
[Pull Requests and Stacks](reference-plugin-github.md).

## Stay Fast Online and Graceful Offline

Separate local server reachability from upstream network reachability.
When online, fetch and prefetch within rate-limit headroom so cached mirrors, pull
requests, diffs, and views stay current and foreground transitions feel instant.
When upstream connectivity drops or degrades—low bandwidth, brief outages, API
flakiness, captive portals, or laptop sleep and wake—keep every locally saved view
usable, including cloud mirrors, because Git objects, pull-request catalogs, and static
assets live on disk.

Never let an upstream outage wipe mounted views, wedge interactive controls, or block
local reads, search, and diffs.
Surface connectivity health and live server activity through the header’s unified
**Cloud Status** control (`#nav-network-btn`, right-aligned beside **Refresh**, while
Info and the Metabrowser menu gear sit beside the root name on the left): a smooth
MenuMeters-style stacked activity meter paired with a sculpted status-colored cloud
glyph (online, degraded, passive offline, manual offline, or server disconnected) backed
by memory-only `GET /api/health`. Clicking Cloud Status opens a scrollable popover
(`#network-status-panel`) with the **Work offline** toggle, per-subsystem health
summaries, and an embedded live JSONL event-log minibrowser (Timeline, Errors, By kind,
Latency, and GitHub API) so transport diagnostics and slow operations stay one click
away without cluttering content views.

Error presentation follows a **Two-Tier Error UX Grammar**: ambient connectivity,
transient, and rate-limit degradations stay out of healthy local Git and cached content
views and surface in Cloud Status instead, while empty, unfetched, or recovery-required
states (such as corrupt saved data offering **Reset saved data**, or missing GitHub
authentication) render a single calm inline notice with at most one primary action.
See [Operational Status](design-system.md#operational-status) and
[Reader Messages](design-system-messages.md).
Ongoing work to coordinate connectivity, refresh health telemetry, and online/offline
fault simulation is tracked in the
[online/offline graceful handling plan](project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md),
alongside
[prefetching what each view shows first](project/specs/active/plan-2026-11-30-prefetch-visible-first.md),
[Mirror Acquisition and Refresh](project/architecture/arch-mirror-acquisition-and-refresh.md),
and [Live Delivery](project/architecture/arch-live-delivery.md).

## Keep Very Large Diffs Readable

Keep comparisons of 100,000-line files browsable.
Send the file list first, load patch text on demand, and draw lines near the viewport.
Fold long runs and preserve the reader’s place when they expand them.

In a head-to-head benchmark, Metabrowser painted the first diff line in roughly half to
a third of GitHub.com’s time on three PRs with 36 to 93 changed files.
GitHub painted first on the 1,031-file PR in that test.
A later benchmark opening a cached 1,031-file PR locally measured about half a second to
the first diff text.
Local comparisons can also show changes beyond GitHub.com’s display limits, within the
local pipeline’s bounds.
See the
[GitHub baseline](../explorations/performance-loop/experiments/exp-040-files-changed-recomputes-the-whole-patch-per-request.md#the-github-baseline),
[prepared comparison benchmark](../explorations/performance-loop/experiments/exp-041-pr-files-use-a-prepared-manifest-and-visible-prefix.md#cold-results),
[GitHub’s diff limits](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits#diff-limits),
and the [Diff Pipeline](project/architecture/arch-diff-pipeline.md#hydration).

## Optimize for Reading and Reviewing

Agents and editors make the changes.
Metabrowser follows their output in place and gives readers a way to inspect it live or
at a fixed revision.
See [Metabrowser Concepts](metabrowser-concepts.md).

## Give Agents the Same Capabilities

Give agents a documented CLI for the same tasks readers can do in the interface.
Check that both clients agree on answers such as matching rows and changed files.
Use `metab TARGET --present` to open the selected file, log, or review in the reader’s
browser or Mac app. See [Agent Workflows](agent-workflows.md),
[Presenting Targets](agent-presenting-targets.md), and the
[Parity Registry](project/architecture/arch-parity-registry.md).

## Design for Hours of Reading

Use shared type and spacing for prose, data, and diffs.
Keep controls next to the content they affect, and leave room for that content.
See the [Design System](design-system.md).

## Make Keyboard Controls Easy to Discover

Use consistent keys for common navigation and review actions.
Hold Shift to show the keys beside their controls, or press `?` for the list.
See [Keyboard Shortcuts](reference-keyboard-shortcuts.md).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
