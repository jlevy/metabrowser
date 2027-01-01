---
examples:
  - name: CPython
    target: https://github.com/python/cpython
    description: Explore Python’s standard library, commit history, and pull requests directly from GitHub.
    search: fractions.py
  - name: Mathlib
    target: https://github.com/leanprover-community/mathlib4
    description: Navigate thousands of Lean 4 mathematical proofs and inspect file sizes across modules.
    search: Pi/Irrational.lean
demos:
  overview: [Overview, "See directory metrics, commit activity, file mix, and treemap at a glance."]
  treemap: [Treemap, "Compare directories by file count and by bytes with instant redraws."]
  pulls: [Pull requests, "Scan over a thousand cached PRs offline, with Guided Review and split diffs."]
  commits: [Commits, "Trace multi-branch Git history and open syntax-highlighted split diffs instantly."]
  documents: [Documents, "Read Markdown with wide tables, LaTeX math, Mermaid diagrams, and a docked outline."]
  search: [Quick Search, "Press T to jump to any file or # to open a pull request from anywhere."]
  grouping: [Grouping, "Group files by age to track live changes, or by type to inspect what a tree holds."]
features:
  - title: Explore large repositories
    href: ../docs/reference-files.md#quick-search
    body: >-
      Open a local tree or GitHub URL and see which directories hold the most files or bytes.
      Jump straight to CPython’s `fractions.py` or Mathlib’s proof that π is irrational.
  - title: Follow agents as they work
    href: ../docs/reference-plugin-agents.md#browsing-agent-history
    body: >-
      Watch files change locally or over SSH. Open a Codex or Claude Code session to inspect
      prompts, tool calls, and outputs live.
  - title: Review pull requests offline
    href: ../docs/reference-plugin-github.md#stack-comparisons
    body: >-
      Search cached PRs, follow Guided Reviews, and compare multi-PR stacks, including large
      diffs past GitHub.com’s display limits.
  - title: Read the whole project
    href: ../docs/reference-files.md#reading-files
    body: >-
      Switch from code to rendered Markdown with wide tables, LaTeX math, and Mermaid diagrams,
      plus built-in views for JSON, YAML, CSV, JSONL, SQLite, and Git history.
  - title: Built for people and agents
    href: ../docs/guide-working-with-agents.md
    body: >-
      Ask your coding agent to open a file, diff, or PR in your window, or use the CLI to
      query the exact same data in scripts.
  - title: Extensible in two files
    href: ../docs/plugin-quickstart.md
    body: >-
      Every built-in view is a plugin. Build a custom view for your own data using the plugin
      SDK with the same navigation and CLI access as the built-ins.
manuals_highlights:
  - [Quick Start, "../README.md#quick-start", "Install paths, built-in views, and scale overview"]
  - [Installation Guide, "../docs/guide-installation.md", "macOS app, uv/CLI setup, Git, gh, and agent skill"]
  - [UI Walkthrough, "../docs/guide-ui-walkthrough.md", "Tour of Files, Commits, Pulls, and keyboard flow"]
  - [Working With Agents, "../docs/guide-working-with-agents.md", "Install the Agent Skill and collaborate with coding agents"]
  - [CLI Reference, "../docs/reference-cli.md", "Every subcommand, flag, setting, and exit code"]
  - [Plugin Quickstart, "../docs/plugin-quickstart.md", "Turn any format or dataset into a native view"]
story:
  heading: Why a New Browser?
  paragraphs:
    - >-
      Finder hasn’t changed in decades. VS Code is clunky, and its plugins are uneven, old, and
      hard to write. Codex, Claude, and Antigravity desktop apps are useful, but they lack basic
      features you want for browsing.
    - >-
      The bottleneck is no longer building things. It’s having a good interface and a clear
      understanding of what your agents are doing.
    - >-
      I built Metabrowser because I believe there should be a better way. It’s still new, but it’s
      the main way I keep track of what my agents are working on. Extending it is as simple as
      asking an agent to write a plugin in Python, HTML, and JavaScript, and it’s inherently CLI-
      and agent-friendly. That’s why I called it a “meta” browser: it’s not so much an app as a
      framework for building visualization experiences over lots of data. I hope you find it useful.
colophon:
  - >-
    Built with 🤍 by [Josh](https://x.com/ojoshe) in San Francisco.
  - >-
    I’d love to hear if you find it useful or what you do with it. It’s free to use under
    AGPL-3.0-or-later; contact me if you need a separate commercial license (Twitter DMs are best).
  - >-
    Metabrowser is [AGPL-3.0-or-later](https://github.com/jlevy/metabrowser/blob/main/LICENSE),
    provided as is without warranty, and built with [KPress](https://github.com/jlevy/kpress),
    [fdu](https://github.com/jlevy/fdu), and [tbd](https://github.com/jlevy/tbd).
---
# Effortlessly browse millions of files and thousands of PRs.

See what dozens or hundreds of agents are changing on local or remote filesystems.
Works offline, extends in two files, and runs in a native macOS app or any web browser.

<!-- demos -->

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
