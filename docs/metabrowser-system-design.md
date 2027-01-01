# Metabrowser System Design and Principles

## Motivation and Rationale

Coding agents now produce files, commits, logs, and pull requests far faster than
traditional tools let people review them.
One task can span hundreds of files and several layers of a pull-request stack.
Both people and agents need to see how changes fit together and trace any result back to
the code, data, or logs behind it.

An agent can start from a folder summary or stack comparison, locate a report or diff,
and open it directly in the reviewer’s window.
The reviewer can inspect the underlying data, switch to a live folder while work is
underway, or pin a revision when both participants need to return to the same evidence
later.

Shorten the path from an overview to the evidence.
Load useful content first and preserve the reader’s place during updates.

### Why a New Browser?

General file managers stop at filenames and thumbnails.
Code editors optimize for editing one buffer at a time inside an IDE chrome built around
keybindings, language servers, and extension hosts.
Web code hosts optimize for remote collaboration over small diffs rather than local
speed at directory scale.

Metabrowser fills the gap between them: a dedicated local browser for reading,
inspecting, and reviewing files, structured data, logs, Git history, and GitHub pull
requests.

Joshua Levy described the original motivation this way:

> I’ve long been frustrated browsing files in Finder, VS Code, and similar tools,
> especially the Markdown, logs, code, and data that pile up while coding with agents.
> Markdown rendering is often absent or clunky; in a folder of 10,000 files I can’t see
> which are largest or newest; tailing a log or reading a large JSON, JSONL, or YAML
> file is hard; and a graphical view of a new file format seems to need a whole VS Code
> extension or Electron app.
> Metabrowser is the tool I wanted instead, and it is now my preferred way to read
> Markdown.

### Where Metabrowser Fits

Metabrowser complements existing tools rather than replacing your editor or code host:

- **Finder** gives macOS users directory navigation, Quick Look previews, and file
  details. Metabrowser adds recent changes across the whole tree, recursive size and
  file-type breakdowns, and native views for structured data, logs, and Git history.
  [Apple’s Finder guide](https://support.apple.com/guide/mac-help/organize-your-files-in-the-finder-mchle9f0a1b2/mac)
- **VS Code** handles editing in large projects and supports custom views, which must
  integrate with VS Code’s document model and webview messaging API. Metabrowser stays
  focused on reading and lets thin plugins register views directly on top of the
  browser’s shared navigation.
  [VS Code custom editor documentation](https://code.visualstudio.com/api/extension-guides/custom-editors)
- **Claude Code, Codex, and Antigravity desktop apps** organize work around agent
  sessions and show previews and diffs in that session context.
  Metabrowser lets a reader follow an agent’s handoff (`metab open`) out into the full
  repository, file tree, structured dataset, or pull-request stack.
  [Claude Code overview](https://code.claude.com/docs/en/overview),
  [Codex app introduction](https://openai.com/index/introducing-the-codex-app/)
- **GitHub** hosts remote discussions, reviews, and status checks.
  Metabrowser uses a local mirror to read long diffs and multi-PR stacks quickly, even
  offline, while linking back to the hosted record on github.com.

## System Design

### Source-First Inventory and File Views

A folder or repository remains the source of the work.
Metabrowser separates whole-tree indexing from single-artifact reading: the background
inventory answers questions about counts, sizes, recency, and file types across the
tree, while file views read and parse only the selected artifact on demand.
This lets a reader open a known report before the inventory finishes and revisit its
context while an agent continues writing nearby files.

### Pinned Git Lifetimes and Live GitHub Metadata

A Git revision pins file contents permanently, so immutable commit snapshots and
revision comparisons can cache without invalidation churn.
Pull requests and multi-PR stacks combine those pinned Git comparisons with separately
refreshed GitHub metadata (review state, discussions, and status checks).
Keeping immutable Git lifetimes separate from live GitHub metadata lets cached diffs
stay fast and permanent while live review state refreshes cheaply without losing the
reader’s place.

### One Surface Across Web, macOS App, CLI, and Plugins

Every selection has an address, a kind, and a data model.
Four clients share that single surface:

- **The web shell** renders the model with a small Python local server and modular HTML,
  CSS, and JavaScript views, light enough to run on a laptop or over SSH on a remote
  host.
- **The macOS App (`Metabrowser.app`)** hosts the same browser interface inside native
  macOS windows with recent folders, managed per-folder servers, and automatic
  bidirectional discovery with `metab`.
- **The `metab` CLI** exposes the same inventories, models, diffs, and routes for
  scripts and coding agents, and hands any target directly to `Metabrowser.app` (or a
  web browser) via `metab open`.
- **Plugins** add a format’s data model or view while inheriting the same addressing,
  navigation, and CLI parity.

See [Metabrowser Concepts](metabrowser-concepts.md),
[Metabrowser Technical Architecture](metabrowser-architecture.md),
[The macOS App](guide-macos-app.md),
[Browser Shell](project/architecture/arch-browser-shell.md), and
[macOS App Architecture](project/architecture/arch-macos-app.md).

### Local-Only Security Boundary

Metabrowser is built exclusively for trusted local filesystems and SSH tunnels to
trusted hosts. The server binds to `127.0.0.1` by default and is never designed or
hardened for public-facing internet hosting.
GitHub access reuses your local `gh` sign-in rather than collecting or storing tokens in
Metabrowser itself, and the operator controls which plugins run.
See the [security policy](../SECURITY.md) and
[Remote Directories](reference-cli.md#remote-directories).

## Design Principles

### Local Performance at Scale

Design for trees of 100,000 files or more, scaling into millions of files with explicit,
measured bounds on filesystem reads and synchronous server work.
Open known files immediately while the background inventory scans, measure time to first
useful view, and scan remote directories on the SSH host before streaming results to the
browser. See the [Scale Benchmark](benchmark-scale.md),
[Performance Engineering and Testing Architecture](arch-performance.md), and
[Remote Directories](reference-cli.md#remote-directories).

### Live Files and Self-Explaining Folders

Use one inventory to power recent changes, recursive counts, byte sizes, file-type
breakdowns, Treemap, Activity, and **Code Analysis** (language and folder metrics via
optional [`fdu`](guide-installation.md#code-analysis-setup-fdu)), alongside agent
session timelines. Filesystem watching keeps directory trees, tables, and tailed logs
current in place, including over SSH, while pinned Git revisions remain fixed and GitHub
mirrors show when they last fetched.
Link every summary directly to the files and events it describes, and make active filter
scopes explicit. See
[Folder Overview and Treemap](reference-files.md#folders-overview-and-treemap),
[Filters and the Recent View](reference-files.md#filters-and-the-recent-view),
[Agent Sessions and Logs](reference-plugin-agents.md), and
[Live Delivery](project/architecture/arch-live-delivery.md).

### Documents as Documents

Render standalone Markdown, folder READMEs, and review prose with KPress so tables,
LaTeX math, Mermaid diagrams, and fenced code stay legible.
Give spreadsheets, tabular data, PDFs, notebooks, structured records, and media native
views while keeping raw source text accessible and resolving local relative links within
the source. See [Browsing Files](reference-files.md) and the
[Design System](design-system.md).

### Extensible Views

Let thin plugins register file or directory kinds and views over a stable SDK without
reaching into shell internals.
Plugins render with HTML and JavaScript, add optional Python hooks for parsing or
queries, and reuse shared components (such as the table grid shared by SQLite and
SoftSchema) so new artifacts gain rich navigation with minimal code.
See the [Plugin Quickstart](plugin-quickstart.md) and
[Plugin SDK Reference](plugin-sdk-reference.md).

### Git, GitHub, and Guided Reviews

Use the same file views across a working tree, a pinned revision, and a cached GitHub
mirror, honoring Git ignore rules in working-tree counts, filters, and search.
Show multi-PR stacks alongside each layer’s individual comparison and flag comparisons
that reflect an earlier head.
Support **Guided Reviews**, narrative walkthroughs authored by humans or coding agents
that pair prose directly with anchored diff excerpts across single pull requests and
whole stacks. See [Git History and Comparisons](reference-git-history.md),
[Pull Requests and Stacks](reference-plugin-github.md), and
[Guided Pull Requests](spec-guided-pull-requests.md).

### Stay Fast Online and Graceful Offline

Separate local server reachability from upstream network reachability.
When online, fetch and prefetch within rate-limit headroom so cached mirrors, pull
requests, diffs, and views stay current and foreground transitions feel instant.
When upstream connectivity drops or degrades (low bandwidth, brief outages, API
flakiness, captive portals, or laptop sleep and wake), keep every locally saved view
usable, including cached cloud mirrors, because Git objects, pull-request catalogs, and
fonts live on disk.

Never let an upstream outage wipe mounted views, wedge interactive controls, or block
local reads, search, and diffs.
Surface ambient connectivity health, live server activity, offline mode, and transport
diagnostics through a single operational status control in the header instead of
cluttering content views.
Error presentation follows a two-tier grammar: ambient connectivity, transient, and
rate-limit degradations stay out of healthy local and cached views, while empty,
unfetched, or recovery-required states render one calm inline notice with at most one
primary action. See [Operational Status](design-system.md#operational-status),
[Reader Messages](design-system-messages.md),
[Caching and Prefetching Architecture](arch-caching.md),
[Mirror Acquisition and Refresh](project/architecture/arch-mirror-acquisition-and-refresh.md),
and [Live Delivery](project/architecture/arch-live-delivery.md).

### Large Diffs Without Collapsing Reviewability

Keep comparisons of 100,000-line files and thousand-file pull requests browsable.
Send the changed-file manifest first, load patch text on demand, draw lines near the
viewport, fold long unchanged runs, and preserve scroll position on expansion.

In head-to-head benchmarks, Metabrowser painted the first diff line in roughly half to a
third of GitHub.com’s time on three pull requests with 36 to 93 changed files; GitHub
painted first on a 1,031-file pull request in that test, while a subsequent local
benchmark on a cached 1,031-file pull request measured about half a second to the first
diff text. Local comparisons also display changes past GitHub.com’s web display limits,
within the local pipeline’s bounds.
See the
[GitHub baseline](../explorations/performance-loop/experiments/exp-040-files-changed-recomputes-the-whole-patch-per-request.md#the-github-baseline),
[prepared comparison benchmark](../explorations/performance-loop/experiments/exp-041-pr-files-use-a-prepared-manifest-and-visible-prefix.md#cold-results),
[GitHub’s diff limits](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits#diff-limits),
and the [Diff Pipeline](project/architecture/arch-diff-pipeline.md#hydration).

### Focused on Reading and Reviewing

Agents and editors author the changes.
Metabrowser is not another IDE: it avoids editor clutter so it can follow live workspace
output or inspect pinned revisions cleanly.
See [Metabrowser Concepts](metabrowser-concepts.md).

### Full CLI Parity for Agents

Every route, kind, and data model the browser consumes has a `metab` CLI equivalent
pinned by golden transcripts.
Agents inspect the exact same matching rows, file rollups, and changed files that humans
see, present any target directly in the reader’s window with `metab open TARGET`, read
offline manuals with `metab docs`, and stay aligned with the installed CLI through the
bundled self-installing [Agent Skill](guide-installation.md#the-agent-skill)
(`metab skill install`). See [Agent Workflows](agent-workflows.md),
[Presenting Targets](agent-presenting-targets.md), and the
[Parity Registry](project/architecture/arch-parity-registry.md).

### Typography for Hours of Reading

Use calibrated fontsets, shared type scales, and generous spacing across prose,
structured data, and diffs.
Keep controls close to the content they affect and leave room for the reading surface.
See the [Design System](design-system.md).

### Discoverable Keyboard Controls

Use consistent single-key shortcuts for common navigation and review actions.
Hold **Shift** to reveal shortcut badges beside their controls, or press `?` for the
complete list. See [Keyboard Shortcuts](reference-keyboard-shortcuts.md).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
