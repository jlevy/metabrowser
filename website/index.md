---
examples:
  - name: This folder
    target: .
  - name: CPython
    target: https://github.com/python/cpython
    search: fractions.py
  - name: Mathlib
    target: https://github.com/leanprover-community/mathlib4
    search: Pi/Irrational.lean
demos:
  overview: [Overview, "See directory metrics, commit activity, file mix, and treemap at a glance."]
  treemap: [Treemap, "Compare directories by file count and by bytes with instant redraws."]
  pulls: [Pull requests, "Scan over a thousand cached PRs offline, with Guided Review and split diffs."]
  commits: [Commits, "Trace multi-branch Git history and open syntax-highlighted split diffs instantly."]
  documents: [Documents, "Read Markdown with wide tables, KaTeX math, Mermaid diagrams, and a docked outline."]
  search: [Quick Search, "Press T to jump to any file or # to open a pull request from anywhere."]
  grouping: [Grouping, "Group files by age to track live changes, or by type to inspect what a tree holds."]
features:
  - title: Explore large repositories
    body: >-
      Open a local tree or GitHub URL and see which directories hold the most files or bytes.
      Try [Quick Search](../docs/reference-files.md#quick-search) on CPython’s `fractions.py`
      or Mathlib’s proof that π is irrational.
  - title: Follow agents as they work
    body: >-
      Watch files change locally or [over SSH](../docs/reference-files.md#browsing-a-remote-host).
      Open a [Codex or Claude Code session](../docs/reference-plugin-agents.md#browsing-agent-history)
      to inspect prompts, tool calls, and outputs live.
  - title: Review pull requests offline
    body: >-
      Search cached PRs, follow a [Guided Review](../docs/spec-guided-pull-requests.md), and compare
      [multi-PR stacks](../docs/reference-plugin-github.md#stack-comparisons)—including large diffs
      past [GitHub.com’s limits](../docs/metabrowser-system-design.md#keep-very-large-diffs-readable).
  - title: Read the whole project
    body: >-
      Switch from code to rendered [Markdown](../docs/reference-files.md#reading-files) with wide
      tables, KaTeX math, and Mermaid diagrams, plus [built-in views](../README.md#built-in-views)
      for JSON, YAML, CSV, Parquet, SQLite, and [Git history](../docs/reference-git-history.md).
  - title: Built for people and agents
    body: >-
      Ask [your coding agent](../docs/guide-working-with-agents.md) to open a file, diff, or PR in
      your window, or use the [CLI](../docs/reference-cli.md) to query the exact same data in scripts.
  - title: Extensible in two files
    body: >-
      Every built-in view is a plugin. [Build a custom view](../docs/plugin-quickstart.md) for your
      own data using the [plugin SDK](../docs/plugin-sdk-reference.md), or
      [compare with VS Code editors](../docs/metabrowser-system-design.md#where-metabrowser-fits).
manuals_highlights:
  - [Quick Start, "../README.md#quick-start", "Install paths, built-in views, and scale overview"]
  - [Installation Guide, "../docs/guide-installation.md", "macOS app, uv/CLI setup, Git, gh, and agent skill"]
  - [UI Walkthrough, "../docs/guide-ui-walkthrough.md", "Tour of Files, Commits, Pulls, and keyboard flow"]
  - [Agent Workflows, "../docs/agent-workflows.md", "Present targets, inspect data, and write review guides"]
  - [CLI Reference, "../docs/reference-cli.md", "Every subcommand, flag, setting, and exit code"]
  - [Plugin Quickstart, "../docs/plugin-quickstart.md", "Turn any format or dataset into a native view"]
---
# The fastest way to browse *millions of files* and *thousands of PRs.*

See what dozens or hundreds of agents are changing on local or remote filesystems.
Works offline, extends in two files, and runs in a native macOS app or any web browser.

<!-- demos -->

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
