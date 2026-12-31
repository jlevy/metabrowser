# Metabrowser Documentation

## Start Here

- [Quick Start](../README.md#quick-start) opens a folder.
- [Installation](guide-installation.md) covers the CLI, Mac app, skill, and GitHub
  setup.
- [UI Walkthrough](guide-ui-walkthrough.md) follows a project through Files, Commits,
  and Pulls, with screenshots.
- [The Mac App](guide-macos-app.md) covers desktop controls and setup.
  [Working With Agents](guide-working-with-agents.md) shows how to ask for a file, log,
  or review.

## Agent Workflows

Start with [Agent Workflows](agent-workflows.md).
It routes to [Presenting Targets](agent-presenting-targets.md),
[Inspecting Data](agent-inspecting-data.md), and
[Pull Request Workflows](agent-pull-request-workflows.md).

## Feature and Format References

- [CLI](reference-cli.md) covers subcommands, outputs, settings, and exit status.
  Run `metab --help` for commands and `metab docs` for installed manuals.
- [Files and Live Updates](reference-files.md) covers folders, file types, summaries,
  and what refreshes automatically.
- [Git History and Comparisons](reference-git-history.md) covers history, revisions, and
  comparisons.
- [GitHub Plugin](reference-plugin-github.md) covers pull requests, stacks, review
  views, and cached and live data.
- [Agents Plugin](reference-plugin-agents.md) covers session lists, event views, live
  logs, and supported inputs.
- [Keyboard Shortcuts](reference-keyboard-shortcuts.md) lists navigation, view, and
  action keys.
- [Guided Pull Requests](spec-guided-pull-requests.md),
  [File Rollup Format](project/architecture/file-rollup-format/file-rollup-format.md),
  and [File Diff Format](project/architecture/file-diff-format/file-diff-format.md)
  specify the formats for reviews, inventories, and changes.

## Product and System Design

- [Metabrowser Concepts](metabrowser-concepts.md) explains the vocabulary of roots,
  sources, addresses, models, and views.
- [Metabrowser System Design and Principles](metabrowser-system-design.md) explains the
  product’s purpose and the choices behind its shared reading model.
- [Design System](design-system.md), [Icon Catalog](design-system-icons.md),
  [Reader Messages](design-system-messages.md), and [Font Notes](font-notes/README.md)
  define the interface’s visual, typographic, and interaction rules.

## Plugin Authoring

Use the [Plugin Quickstart](plugin-quickstart.md) to build a first plugin, the
[Plugin SDK Reference](plugin-sdk-reference.md) for extension contracts, and
[Adding a Programming Language](plugin-adding-a-language.md) for recognition and syntax
highlighting.

## Technical Architecture

[Metabrowser Technical Architecture](metabrowser-architecture.md) traces a request
through the code and links to the
[subsystem and plugin architecture references](project/README.md#architecture).
Start with [Performance Engineering and Testing Architecture](arch-performance.md) for
the end-to-end backend, frontend, and measurement design, and
[Caching and Prefetching Architecture](arch-caching.md) for the five-tier caching,
prefetching, concurrency, and invalidation model; together they link to
[Rendering Large Content](arch-large-content-rendering.md),
[Web Performance](arch-web-performance.md), and the
[Engine Performance Model](arch-engine-performance-model.md).

## Contributor Procedures

- [Development Workflow](dev-workflow.md), [End-to-End Testing](dev-e2e-testing.md),
  [Publishing](dev-publishing.md), and [Building the Mac App](../apps/macos/README.md)
  cover setup, verification, and releases.
- [Real-Time Debugging](dev-realtime-debugging.md) covers fault isolation.
  The [Scale Benchmark](benchmark-scale.md) records measurements on large directories.
- The [security policy](../SECURITY.md) and
  [supply-chain policy](../SUPPLY-CHAIN-SECURITY.md) cover trust, reporting, and
  dependencies.
- [Changelog](../CHANGELOG.md), [roadmap](../TODO.md), and
  [project records](project/README.md) track releases, planned work, and evidence.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
