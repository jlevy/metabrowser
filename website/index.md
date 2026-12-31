---
mac_download: https://github.com/jlevy/metabrowser/releases/download/macos-v0.2.0/Metabrowser-0.2.0-arm64.dmg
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
  overview: [Overview, "Open Metabrowser’s own repository and read the README alongside the file tree."]
  treemap: [Treemap, "Compare Flowmark’s directories by file count and by bytes."]
  documents: [Documents, "Read wide tables, typeset math, and Mermaid diagrams in Markdown."]
  pulls: [Pull requests, "Scan more than a thousand PRs and read the rendered documents in two reviews."]
  search: [Quick Search, "Press T to jump to a file or type # to find a pull request."]
  grouping: [Grouping, "Group files by age to find recent changes, then by type to see what changed."]
  network: [Network, "Inspect GitHub API calls made through gh, their status codes, and response times."]
---
# The fastest way to browse **millions of files** and **thousands of PRs.**

See what dozens or hundreds of agents are changing on local or remote filesystems.
Works offline. Fully extensible.
Built for people and agents.

<!-- demos -->

## Features

**Explore large repositories.** Open a GitHub URL and see which directories hold the
most files or bytes.
Try [Quick Search](../docs/reference-files.md#quick-search) on CPython’s `fractions.py`
or Mathlib’s proof that π is irrational.

**Follow agents as they work.** Watch files change locally or
[over SSH](../docs/reference-files.md#browsing-a-remote-host).
Open a
[Codex or Claude Code session](../docs/reference-plugin-agents.md#browsing-agent-history)
to see the prompt, tool calls, and results.

**Review pull requests offline.** Search cached PRs, read a discussion, and compare
[a stack of changes](../docs/reference-plugin-github.md#stack-comparisons).
See how fast diffs open
[compared with GitHub.com](../docs/metabrowser-system-design.md#keep-very-large-diffs-readable).

**Read the whole project.** Switch from code to a rendered
[document](../docs/reference-files.md#reading-files) with wide tables, equations, and
Mermaid diagrams. Follow a file back through
[Git history](../docs/reference-git-history.md).

**Inspect network activity.** See which GitHub API calls ran, how long they took, and
which requests used the cache.

**Work from the terminal.** Ask [your agent](../docs/guide-working-with-agents.md) to
open a diff for review.
Use the [CLI](../docs/reference-cli.md) to inspect the same data in a script.

## Plugins

Every built-in view is a plugin.
[Build a view in two files](../docs/plugin-quickstart.md) to turn your own data into a
table, chart, or interactive report.
The [plugin SDK](../docs/plugin-sdk-reference.md) gives it the same navigation and CLI
access as the built-ins.
[Compare with a VS Code custom editor](../docs/metabrowser-system-design.md#where-metabrowser-fits).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
