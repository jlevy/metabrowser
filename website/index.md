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
  overview: [Overview, "Open Metabrowser’s own repository and read the README alongside the file tree."]
  treemap: [Treemap, "Compare the size of Flowmark’s directories by file count and by bytes."]
  documents: [Documents, "Read wide tables, typeset math, and Mermaid diagrams in Markdown."]
  pulls: [Pull requests, "Scan more than a thousand PRs and read the rendered documents in two reviews."]
  search: [Quick Search, "Press T to jump to a file or type # to find a pull request."]
  grouping: [Grouping, "Group files by age to find recent changes, then by type to see what changed."]
  network: [Network, "Inspect individual API calls and their response times in the Network tab."]
---
# The fastest way to browse **millions of files** and **thousands of PRs.**

See what dozens or hundreds of agents are changing on local or remote filesystems.
Works offline. Fully extensible.

<!-- demos -->

## Features

**Agents** — Follow
[active sessions](https://github.com/jlevy/metabrowser/blob/main/docs/reference-plugin-agents.md#browsing-agent-history)
or watch files change
[over SSH](https://github.com/jlevy/metabrowser/blob/main/docs/reference-files.md#browsing-a-remote-host).
Ask
[your agent](https://github.com/jlevy/metabrowser/blob/main/docs/guide-working-with-agents.md)
to open a diff for review.

**GitHub** — Jump from a cached PR to its diff, even offline.
[Compare load times with GitHub.com](https://github.com/jlevy/metabrowser/blob/main/docs/metabrowser-system-design.md#keep-very-large-diffs-readable).

**Large repos** — Find the code for fractions in CPython or the proof that π is
irrational in Mathlib.

## Plugins

Every built-in view is a plugin.
[Build your own in two files](https://github.com/jlevy/metabrowser/blob/main/docs/plugin-quickstart.md),
without the setup of a
[VS Code custom editor](https://github.com/jlevy/metabrowser/blob/main/docs/metabrowser-system-design.md#where-metabrowser-fits).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
