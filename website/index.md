---
examples:
  - name: CPython
    target: https://github.com/python/cpython
    description: Explore Python’s standard library, commit history, and pull requests from GitHub.
    search: fractions.py
  - name: Mathlib
    target: https://github.com/leanprover-community/mathlib4
    description: Navigate thousands of Lean 4 mathematical proofs and inspect file sizes across modules.
    search: Pi/Irrational.lean
demos:
  overview: [Overview, "See directory metrics, commit activity, file mix, and treemap at a glance."]
  treemap: [Treemap, "Compare directories by file count or bytes with instant redraws."]
  pulls: [Pull requests, "Scan over a thousand cached PRs offline, with Guided Review and split diffs."]
  commits: [Commits, "Trace multi-branch Git history and open syntax-highlighted split diffs."]
  documents: [Documents, "Read Markdown with wide tables, LaTeX math, Mermaid diagrams, and a docked outline."]
  search: [Quick Search, "Press T to jump to any file or # to open a pull request from anywhere."]
  grouping: [Grouping, "Group files by age to track live changes, or by type to inspect what a tree holds."]
manuals_highlights:
  - [Quick Start, "../README.md#quick-start", "Install paths, built-in views, and scale overview"]
  - [Installation Guide, "../docs/guide-installation.md", "macOS app, uv and CLI setup, Git, gh, and the Agent Skill"]
  - [System Design Principles, "../docs/metabrowser-system-design.md", "Motivation, offline-first architecture, and core design principles"]
  - [Working with Agents, "../docs/guide-working-with-agents.md", "Install the Agent Skill and collaborate with coding agents"]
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
      The bottleneck is no longer building things. It’s having a clear interface to understand what
      your agents are doing.
    - >-
      I built Metabrowser because there should be a better way. It’s the primary way I keep track
      of what my agents are working on.
    - >-
      Metabrowser is inherently both human- and agent-friendly, using one codebase for its CLI and
      its rich user interface. Extending it is as simple as asking an agent to write a plugin.
    - >-
      With a decoupled Python backend and a simple, fast JavaScript frontend, you or your agents
      can extend it for new file types, remote or custom filesystems, and text or graphical
      visualizations.
    - >-
      That’s why I called it a “meta” browser: it’s not just an app, but a framework for effortless
      visual collaboration with your agents. I hope you find it useful.
    - >-
      Read [Metabrowser System Design Principles](../docs/metabrowser-system-design.md) for the full
      motivation, architecture, and principles.
colophon:
  - >-
    Built with 🤍 by [Josh](https://x.com/ojoshe) in San Francisco.
  - >-
    Metabrowser is 100% agent-written, mostly with Neon, with review and earlier components by
    Astra and Fable.
  - - Typography with [KPress](https://github.com/jlevy/kpress)
    - Codebase analysis with [fdu](https://github.com/jlevy/fdu)
    - Videos made by [vidtk](https://github.com/jlevy/vidtk)
    - Testing with [tryscript](https://github.com/jlevy/tryscript)
    - Agentic workflows and code quality from [tbd](https://github.com/jlevy/tbd)
    - Performance loops and tabular data with [SoftSchema](https://github.com/jlevy/softschema)
    - Documentation follows [Practical Prose](https://github.com/jlevy/practical-prose) guidelines
  - >-
    I’d love to hear if you find it useful or what you do with it.
  - >-
    Metabrowser is free to use under
    [AGPL-3.0-or-later](https://github.com/jlevy/metabrowser/blob/main/LICENSE) and is provided as
    is without warranty. Contact me if you are interested in a commercial license (Twitter DMs are
    best).
---
# Effortlessly browse millions of files and thousands of PRs.

See what dozens or hundreds of agents are changing on local or remote filesystems.
Works offline, extends in two files, and runs in a native macOS app or any web browser.

<!-- demos -->

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
