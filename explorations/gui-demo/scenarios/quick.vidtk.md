---
# Hero overview demo: clean-background drop-in intro, folder Overview & Treemap tooltips,
# Quick Search (T) with zoom to a rich Mermaid Markdown doc, Hold Shift shortcut reveal,
# and Pull Request #974 Guided Review, PR Commits (M), and Changes (G).
#
# Every key is in docs/reference-keyboard-shortcuts.md, and a letter means its key pressed alone.
# Every target and wait is a name in targets.yaml.
format: vidtk/v1.0
title: "Metabrowser: browse code, docs, and pull requests"
url: $METABROWSER_DEMO_URL
video:
  backend: macos
  camera: { frame: true }
  overlays: true
  scale: 2
  hold_end: 1.5
  webp: { fps: 12, quality: 76, compression_level: 6, width: 1200 }
  still: { at: 0 }
stage:
  style: studio
  backdrop: mist
  padding: 36
  badges_position: bottom-center
  badges_size: large
  captions: false
  chapters: false
  title: false
  callout_surface: glass
  callout_position: lower-center
  callout_size: large
  callout_fade: 0.35
publish: { name: metabrowser-demo, fallback: still }
window: { width: 1200, height: 820, theme: light }
targets: targets.yaml
pointer: { seed: 7 }
typing: { seed: 21 }
hygiene:
  allow:
    - text: "Joshua Levy"
      reason: the repository's public Git commit and pull-request author, not the operator's account
lead_in: 0
tail: 0.5
steps:
  - chapter: Intro
    callout:
      eyebrow: METABROWSER
      title: Browse code, docs, and pull requests
      body: Native speed for repositories, Mermaid diagrams, Git history, and GitHub.
      surface: backdrop
      position: center
      size: large
      fade_in: 0
      fade_out: 0.45
    hold: 2.0
  - chapter: Overview
    callout:
      title: Live Repository Overview
      body: File mix, recency, and top contributors on every folder.
      seconds: 2.0
    hold: 2.2
  - chapter: Treemap
    key: M
    wait: treemap.ready
    callout:
      title: Interactive Treemap
      body: Press M to size every directory by files or bytes.
      seconds: 2.0
    hold: 0.9
  - hover: overview.cell(src/)
    wait: tooltip.shows(src)
    hold: 1.3
  - chapter: Quick Search
    key: T
    wait: palette.open
    zoom: { to: palette.dialog, scale: 1.36 }
    hold: 0.35
  - type: diff-syntax-highlighting
    wait: palette.searched(plan-2026-08-24-diff-syntax-highlighting-and-layouts.md)
    hold: 0.45
  - key: Enter
    wait: diagram.rendered(docs/project/specs/done/plan-2026-08-24-diff-syntax-highlighting-and-layouts.md)
    zoom: out
    hold: 0.55
  - chapter: Rich Docs
    scroll: { over: preview.pane, by: 2450, duration: 1.0, move_pointer: false }
    callout:
      title: Rich Markdown & Mermaid
      body: Diagrams, tables, and a docked outline rendered natively.
      seconds: 2.1
    hold: 2.2
  - chapter: Keyboard First
    key: { hold: Shift, seconds: 2.0 }
    wait: key.reveal
    callout:
      title: Keyboard-First Navigation
      body: Hold Shift anywhere to reveal every live shortcut.
      seconds: 2.1
    hold: 0.4
  - chapter: Pull Requests
    key: "#"
    wait: palette.ready
    hold: 0.35
  - type: "974"
    wait: "palette.selected(#974)"
    hold: 0.45
  - key: Enter
    wait: pull.guide(974)
    hold: 0.9
  - click: guide.step(2)
    wait: guide.step.active(1)
    callout:
      title: Guided Pull Request Reviews
      body: Walk through complex changes step by step with an outline.
      seconds: 2.1
    hold: 2.2
  - key: M
    wait: pull.commits.ready
    callout:
      title: Per-Commit Diffs & Checks
      body: Press M to inspect each commit inside a pull request.
      seconds: 2.0
    hold: 2.1
  - key: G
    wait: pull.on(Changes)
    hold: 1.4
  - chapter: Outro
    callout:
      eyebrow: METABROWSER
      title: Your repository, at native speed
      body: github.com/jlevy/metabrowser
      surface: backdrop
      position: center
      size: large
      persist: true
      fade_in: 0.4
      fade_out: 0
    hold: 1.1
---
# Metabrowser Hero Demo

## Purpose

The flagship ~25-second demo of Metabrowser for the README and sharing: drop-in intro
title card, folder Overview and interactive Treemap (`M`), Quick Search (`T`) into a
rich Markdown document with a live Mermaid flowchart, Hold `Shift` shortcut reveal, and
GitHub Pull Request Guided Review (`R`), PR Commits (`M`), and Changes (`G`) with
prominent lower-middle keystroke badges and frosted translucent callouts.

## Regenerate

```shell
make demo-check
make demo DEMO=quick-macos-frame
make demo-render DEMO=quick-macos-frame
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
