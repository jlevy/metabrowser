---
# Hero overview demo: folder Overview & Treemap tooltips, Quick Search (T) with zoom to a
# rich Mermaid Markdown doc, Hold Shift shortcut reveal, and Pull Request #974 Guided
# Review + Changes.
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
  webp: { fps: 30, quality: 82, compression_level: 4, width: 1200 }
  still: { at: 0 }
stage:
  style: studio
  backdrop: mist
  padding: 36
  chapters: false
  title: false
publish: { name: metabrowser-demo, fallback: still }
window: { width: 1200, height: 820, theme: light }
targets: targets.yaml
pointer: { seed: 7 }
typing: { seed: 21 }
captions: { min_seconds: 2.2, fade: 0.2 }
hygiene:
  allow:
    - text: "Joshua Levy"
      reason: the repository's public Git commit and pull-request author, not the operator's account
lead_in: 0.4
tail: 0.8
steps:
  - chapter: Overview
    caption: "Every folder opens with a live repository overview."
    hold: 2.3
  - chapter: Treemap
    key: M
    wait: treemap.ready
    caption: "Press M for an interactive treemap by files or bytes."
    hold: 0.7
  - hover: overview.cell(src/)
    wait: tooltip.shows(src)
    hold: 1.2
  - chapter: Quick Search
    key: T
    wait: palette.open
    caption: "Press T to jump to any file in milliseconds."
    zoom: { to: palette.dialog, scale: 1.38 }
    hold: 0.3
  - type: diff-syntax-highlighting
    wait: palette.searched(plan-2026-08-24-diff-syntax-highlighting-and-layouts.md)
    hold: 0.45
  - key: Enter
    wait: diagram.rendered(docs/project/specs/done/plan-2026-08-24-diff-syntax-highlighting-and-layouts.md)
    zoom: out
    hold: 0.55
  - chapter: Rich Docs
    scroll: { over: preview.pane, by: 2050, duration: 1.1, move_pointer: false }
    caption: "Markdown renders with live Mermaid diagrams and tables."
    hold: 1.4
  - chapter: Keyboard First
    key: { hold: Shift, seconds: 2.0 }
    wait: key.reveal
    caption: "Hold Shift anywhere to reveal every live keyboard shortcut."
    hold: 0.3
  - chapter: Pull Requests
    key: "#"
    wait: palette.ready
    caption: "Press # to open any GitHub pull request by number."
    hold: 0.3
  - type: "974"
    wait: "palette.selected(#974)"
    hold: 0.45
  - key: Enter
    wait: pull.guide(974)
    hold: 1.0
  - click: guide.step(2)
    wait: guide.step.active(1)
    caption: "Walk through changes step by step with Guided Review."
    hold: 1.7
  - key: G
    wait: pull.on(Changes)
    caption: "Press G for rendered doc diffs and syntax-highlighted changes."
    hold: 1.6
---
# Metabrowser Hero Demo

## Purpose

The flagship ~23-second demo of Metabrowser for the README and sharing: folder Overview
and Treemap, Quick Search (`T`) into a rich Markdown document with a live Mermaid
flowchart, Hold `Shift` shortcut reveal, and GitHub Pull Request Guided Review (`R`)
plus split diffs (`G`).

## Regenerate

```shell
make demo-check
make demo DEMO=quick-macos-frame
make demo-render DEMO=quick-macos-frame
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
