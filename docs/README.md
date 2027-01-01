# Metabrowser Documentation

## Start Here

- [Quick Start](../README.md#quick-start) opens a folder.
- [Installation](guide-installation.md) covers `Metabrowser.app`, the `metab` CLI, the
  Agent Skill, updates, uninstall, and GitHub setup.
- [UI Walkthrough](guide-ui-walkthrough.md) follows a project through Files, Commits,
  and Pulls, with screenshots.
- [The macOS App](guide-macos-app.md) covers desktop controls, settings, and updates.
- [Working With Agents](guide-working-with-agents.md) covers installing the Agent Skill,
  asking an agent to show a file, log, or pull request, CLI data parity, and
  agent-authored guided reviews.
- [System Design and Principles](metabrowser-system-design.md) explains why Metabrowser
  exists, where it fits alongside editors and agent apps, its local-first architecture,
  and the principles behind its reading and review model.

## Agent Workflows

The published [`metabrowser` agent skill](../skills/metabrowser/SKILL.md) routes coding
agents to these manuals via `metab docs`. Start with
[Agent Workflows](agent-workflows.md), which routes to
[Presenting Targets](agent-presenting-targets.md),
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
- [Guided Pull Requests](spec-guided-pull-requests.md) explains why and how guided
  reviews work for single pull requests and multi-PR stacks, including description
  storage, anchored references, UI and CLI reading, and staleness tracking.
- [File Rollup Format](project/architecture/file-rollup-format/file-rollup-format.md)
  and [File Diff Format](project/architecture/file-diff-format/file-diff-format.md)
  specify the machine-readable formats for inventories and changes.

## Product and System Design

- [System Design and Principles](metabrowser-system-design.md) covers motivation, where
  Metabrowser fits, system boundaries, and core design principles.
- [Metabrowser Concepts](metabrowser-concepts.md) explains the vocabulary of roots,
  sources, addresses, models, and views.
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
- [Changelog](../CHANGELOG.md) and [project records](project/README.md) track releases,
  architecture, plans, and evidence.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
