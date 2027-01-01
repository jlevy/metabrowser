---
# Hero overview demo: local web app or native macOS app scaling to millions of files.
# Covers repository overview (summary, activity, file mix, rendered README), directory
# treemap, cached GitHub pull requests and PR stacks (scrolling PR list + fast local diffs),
# local Git commit history (scrolling commits + commit diff), Quick Search (T),
# full-featured Markdown (tables, LaTeX math, Mermaid), Hold Shift shortcuts, and dozens of
# extensible file plugins.
#
# Every key is in docs/reference-keyboard-shortcuts.md, and a letter means its key pressed alone.
# Every target and wait is a name in targets.yaml.
format: vidtk/v1.0
title: "Metabrowser: browse files, docs, pull requests, and commits"
url: $METABROWSER_DEMO_URL
video:
  backend: macos
  camera: { frame: true }
  overlays: true
  scale: 2
  hold_end: 1.5
  webp: { fps: 5, quality: 68, compression_level: 6, width: 1080 }
  still: { at: 0 }
stage:
  style: studio
  badges_size: large
  captions: false
  chapters: false
  callout_fade: 0.75
  accent: "#9C62D5"
  title_bar_mark: ../assets/mb-titlebar-mark.svg
publish: { name: metabrowser-demo, fallback: still }
window: { width: 1200, height: 820, theme: light }
targets: targets.yaml
pointer: { seed: 7 }
typing: { seed: 21 }
hygiene:
  allow:
    - text: "Joshua Levy"
      reason: the repository's public Git commit and pull-request author, not the operator's account
    - text: "joshua@cal.berkeley.edu"
      reason: the repository's public Git author email in commit history, not private data
lead_in: 0
tail: 0.5
warmup:
  reload: false
  timeout: 60
  steps:
    - click: view.tab(treemap)
      wait: treemap.ready
    - click: nav.tab(git)
      wait: commits.listed
    - scroll: { over: nav.pane, by: 440, duration: 0.2, move_pointer: false }
    - click: commit.row(18)
      wait: commit.shows(18)
    - key: T
      wait: palette.open
    - type: design-system.md
      wait: palette.searched(design-system.md)
    - key: Enter
      wait: preview.shows(docs/design-system.md)
    - key: T
      wait: palette.open
    - type: arch-caching.md
      wait: palette.searched(arch-caching.md)
    - key: Enter
      wait: diagram.rendered(docs/arch-caching.md)
    - click: nav.tab(pulls)
      wait: pulls.landed
    - key: "#"
      wait: palette.ready
    - type: "974"
      wait: "palette.selected(#974)"
    - key: Enter
      wait: pull.guide(974)
    - click: pull.tab(Conversation)
      wait: pull.on(Conversation)
    - click: pull.tab(Changes)
      wait: pull.on(Changes)
    - key: "0"
      wait: home
steps:
  - chapter: Intro
    callout:
      image: ../../../images/metabrowser-icon.png
      image_height: 144
      wordmark: Metabrowser
      title: Complete visibility into large repositories
      body: |-
        Fast enough to browse millions of files
        Offline, cached browsing of GitHub PRs
        Agent-friendly and extensible UI
        Local web app or native macOS app
      surface: backdrop
      position: center
      size: medium
      fade_in: 0
      fade_out: 0.9
    hold: 2.3
  - chapter: Overview
    callout:
      title: Repository overview
      body: Commits, contributors, pull requests, and releases across up to millions of files.
      seconds: 2.1
    hold: 1.8
  - scroll: { over: preview.pane, by: 560, duration: 0.85, move_pointer: false }
    callout:
      title: Activity, file mix, and README
      body: Recent activity, file-type totals, and the repository README in one view.
      seconds: 2.3
    hold: 1.0
  - scroll: { over: preview.pane, by: 960, duration: 0.95, move_pointer: false }
    hold: 1.2
  - chapter: Treemap
    click: view.tab(treemap)
    wait: treemap.ready
    callout:
      title: Directory treemap
      body: Inspect file counts and byte sizes across every directory.
      seconds: 2.1
    hold: 0.7
  - hover: overview.cell(src/)
    wait: tooltip.shows(src)
    hold: 1.0
  - chapter: Commits
    click: nav.tab(git)
    wait: commits.listed
    callout:
      title: Local Git commit history
      body: Browse the full commit graph and syntax-highlighted diffs locally.
      seconds: 2.3
    hold: 1.0
  - scroll: { over: nav.pane, by: 440, duration: 0.9, move_pointer: false }
    hold: 0.7
  - click: commit.row(18)
    wait: commit.shows(18)
    hold: 1.0
  - chapter: Quick Search
    key: T
    wait: palette.open
    zoom: { to: palette.dialog, scale: 1.36 }
    callout:
      title: Quick Search
      body: Press T to jump straight to any file, doc, or pull request.
      seconds: 2.0
    hold: 0.35
  - type: design-system.md
    wait: palette.searched(design-system.md)
    hold: 0.35
  - key: Enter
    wait: preview.shows(docs/design-system.md)
    zoom: out
    hold: 0.4
  - chapter: Docs and Math
    key: "\\"
    wait: nav.hidden
    hold: 0.35
  - scroll: { over: preview.pane, by: 560, duration: 0.8, move_pointer: false }
    hold: 0.35
  - click: doc.toc(Typography)
    wait: settled
    hold: 0.35
  - scroll: { over: preview.pane, by: 1620, duration: 1.0, move_pointer: false }
    callout:
      title: Full-featured Markdown & math
      body: Prose, tables, section outlines, and KaTeX LaTeX math rendered locally.
      seconds: 2.4
    hold: 1.8
  - chapter: Diagrams
    key: T
    wait: palette.open
    hold: 0.2
  - type: arch-caching.md
    wait: palette.searched(arch-caching.md)
    hold: 0.25
  - key: Enter
    wait: diagram.rendered(docs/arch-caching.md)
    hold: 0.3
  - scroll: { over: preview.pane, by: 660, duration: 0.85, move_pointer: false }
    callout:
      title: Live Mermaid diagrams
      body: Architecture flowcharts and diagrams render natively inside Markdown docs.
      seconds: 2.2
    hold: 1.5
  - chapter: Pull Requests
    key: "\\"
    wait: nav.shown
    hold: 0.25
  - click: nav.tab(pulls)
    wait: pulls.landed
    callout:
      title: Thousands of PRs and stacks
      body: Browse and review cached GitHub pull requests and stacks rapidly offline.
      seconds: 2.5
    hold: 0.5
  - scroll: { over: preview.pane, by: 520, duration: 0.85, move_pointer: false }
    hold: 0.4
  - scroll: { over: nav.pane, by: 420, duration: 0.85, move_pointer: false }
    hold: 0.4
  - key: "#"
    wait: palette.ready
    callout:
      title: Search PRs instantly
      body: Press # (or T) to jump straight to any pull request by number or title.
      seconds: 2.0
    hold: 0.3
  - type: "974"
    wait: "palette.selected(#974)"
    hold: 0.35
  - key: Enter
    wait: pull.guide(974)
    hold: 0.6
  - click: pull.tab(Conversation)
    wait: pull.on(Conversation)
    hold: 0.7
  - click: pull.tab(Changes)
    wait: pull.on(Changes)
    callout:
      title: Large diffs, cached locally
      body: Local caching keeps large GitHub PR diffs fast, with Split and Unified views.
      seconds: 2.3
    hold: 1.1
  - scroll: { over: preview.pane, by: 480, duration: 0.85, move_pointer: false }
    hold: 0.7
  - chapter: Shortcuts
    key: { hold: Shift, seconds: 1.6 }
    wait: key.reveal
    callout:
      title: Keyboard shortcuts
      body: Hold Shift at any time to see every keyboard shortcut on screen.
      seconds: 2.0
    hold: 0.4
  - chapter: Outro
    callout:
      image: ../../../images/metabrowser-icon.png
      image_height: 144
      wordmark: Metabrowser
      title: Browse any directory — extensible with any coding agent
      body: |-
        PDFs, CSVs, Parquet, SQLite, JSON, YAML, Markdown, PRs, commits, and more.
        CLI: uv tool install metabrowser@latest · then run metab serve .
        Or download the native macOS app at github.com/jlevy/metabrowser
      surface: backdrop
      position: center
      size: medium
      persist: true
      fade_in: 0.85
      fade_out: 0
    hold: 3.0
---
# Metabrowser Hero Demo

## Purpose

The main overview of Metabrowser for the README and sharing: local web app and native
macOS app scaling to millions of files, repository overview (summary, activity, file
mix, and rendered README), directory treemap, local Git commit history, Quick Search
(`T`) to `docs/design-system.md` (with distraction-free docked outline and KaTeX LaTeX
math) and `docs/arch-caching.md` (live Mermaid diagrams), cached GitHub pull requests
and PR stacks working offline with fast local diffs, Hold `Shift` keyboard shortcuts,
and a closing summary of built-in formats (PDFs, CSVs, Parquet, SQLite databases, JSON,
YAML, images, logs) plus plugins easily extended with a coding agent.

## Regenerate

```shell
make demo-check
make demo DEMO=quick-macos-frame
make demo-render DEMO=quick-macos-frame
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
