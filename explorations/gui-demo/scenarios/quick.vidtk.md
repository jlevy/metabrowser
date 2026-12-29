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
  webp: { fps: 7, quality: 76, compression_level: 6, width: 1200 }
  still: { at: 0 }
stage:
  style: studio
  backdrop: mist
  padding: 36
  badges_position: bottom-left
  badges_size: large
  captions: false
  chapters: false
  title: false
  callout_surface: glass
  callout_position: lower-right
  callout_size: medium
  callout_fade: 0.75
  accent: "#9C62D5"
  title_bar_mark: ../assets/mb-titlebar-mark.svg
  title_bar_mark_height: 13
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
    - type: diff-syntax-highlighting
      wait: palette.searched(plan-2026-08-24-diff-syntax-highlighting-and-layouts.md)
    - key: Enter
      wait: diagram.rendered(docs/project/specs/done/plan-2026-08-24-diff-syntax-highlighting-and-layouts.md)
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
    hold: 2.4
  - chapter: Overview
    callout:
      title: Repository overview
      body: Commits, contributors, pull requests, and releases across up to millions of files.
      seconds: 2.1
    hold: 1.9
  - scroll: { over: preview.pane, by: 560, duration: 0.85, move_pointer: false }
    callout:
      title: Activity, file mix, and README
      body: Recent activity, file-type totals, and the repository README in one view.
      seconds: 2.4
    hold: 1.1
  - scroll: { over: preview.pane, by: 960, duration: 0.95, move_pointer: false }
    hold: 1.4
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
    hold: 1.1
  - chapter: Pull Requests
    click: nav.tab(pulls)
    wait: pulls.landed
    hold: 0
  - click: pull.tab(Conversation)
    wait: pull.on(Conversation)
    callout:
      title: Thousands of PRs and stacks
      body: GitHub pull requests and PR stacks are cached locally and work offline.
      seconds: 2.5
    hold: 1.0
  - scroll: { over: nav.pane, by: 420, duration: 0.9, move_pointer: false }
    hold: 0.9
  - click: pull.tab(Changes)
    wait: pull.on(Changes)
    callout:
      title: Large diffs, cached locally
      body: Local caching keeps large GitHub PR diffs fast, with Split and Unified views.
      seconds: 2.3
    hold: 1.3
  - scroll: { over: preview.pane, by: 480, duration: 0.85, move_pointer: false }
    hold: 0.9
  - chapter: Commits
    click: nav.tab(git)
    wait: commits.listed
    callout:
      title: Local Git commit history
      body: Browse the full commit graph and syntax-highlighted diffs locally.
      seconds: 2.4
    hold: 1.1
  - scroll: { over: nav.pane, by: 440, duration: 0.9, move_pointer: false }
    hold: 0.8
  - click: commit.row(18)
    wait: commit.shows(18)
    hold: 1.0
  - chapter: Quick Search
    key: T
    wait: palette.open
    zoom: { to: palette.dialog, scale: 1.36 }
    hold: 0.3
  - type: diff-syntax-highlighting
    wait: palette.searched(plan-2026-08-24-diff-syntax-highlighting-and-layouts.md)
    hold: 0.4
  - key: Enter
    wait: diagram.rendered(docs/project/specs/done/plan-2026-08-24-diff-syntax-highlighting-and-layouts.md)
    zoom: out
    hold: 0.45
  - chapter: Docs
    scroll: { over: preview.pane, by: 2450, duration: 0.95, move_pointer: false }
    callout:
      title: Full-featured Markdown
      body: Tables, LaTeX math, Mermaid diagrams, and section outlines rendered locally.
      seconds: 2.4
    hold: 1.9
  - chapter: Shortcuts
    key: { hold: Shift, seconds: 1.6 }
    wait: key.reveal
    callout:
      title: Keyboard shortcuts
      body: Press T for Quick Search, or hold Shift to see every keyboard shortcut.
      seconds: 2.1
    hold: 0.4
  - chapter: Plugins
    callout:
      eyebrow: EXTENSIBLE PLUGINS
      title: Dozens of plugins for any file type
      body: |-
        Code, Markdown, JSON, YAML, Parquet, images, logs, and more.
        Easily extended with your own plugins.
      surface: backdrop
      position: center
      size: medium
      fade_in: 0.85
      fade_out: 0.85
    hold: 2.4
  - chapter: Outro
    callout:
      image: ../../../images/metabrowser-icon.png
      image_height: 144
      wordmark: Metabrowser
      body: |-
        Local web app and native macOS
        github.com/jlevy/metabrowser
      surface: backdrop
      position: center
      size: medium
      persist: true
      fade_in: 0.85
      fade_out: 0
    hold: 1.3
---
# Metabrowser Hero Demo

## Purpose

The main overview of Metabrowser for the README and sharing: local web app and native
macOS app scaling to millions of files, repository overview (summary, activity, file
mix, and rendered README), directory treemap, thousands of cached GitHub pull requests
and PR stacks working offline with fast local diffs, local Git commit history, followed
by Quick Search (`T`), full-featured Markdown (tables, LaTeX math, Mermaid), Hold
`Shift` keyboard shortcuts, and extensible file plugins.

## Regenerate

```shell
make demo-check
make demo DEMO=quick-macos-frame
make demo-render DEMO=quick-macos-frame
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
