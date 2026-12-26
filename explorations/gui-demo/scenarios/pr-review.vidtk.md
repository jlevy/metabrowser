---
# Feature clip 3: Pulls tab (P), # Quick Search, multi-step Guided Review (R),
# Rendered Docs diff (D), and Code Changes (G) with Split / Unified toggle (L).
format: vidtk/v1.0
title: "Metabrowser: pull requests, guided reviews, and rendered diffs"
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
window: { width: 1200, height: 820, theme: light }
targets: targets.yaml
pointer: { seed: 17 }
typing: { seed: 31 }
captions: { min_seconds: 2.2, fade: 0.2 }
hygiene:
  allow:
    - text: "Joshua Levy"
      reason: the repository's public GitHub pull-request author, not the operator's account
lead_in: 0.4
tail: 0.8
steps:
  - chapter: Pulls
    key: P
    wait: pulls.landed
    caption: "Press P to browse pull requests, stacks, and change summaries."
    hold: 2.0
  - chapter: Quick Search
    key: "#"
    wait: palette.ready
    caption: "Press # to jump directly to any pull request by number."
    hold: 0.35
  - type: "974"
    wait: "palette.selected(#974)"
    hold: 0.45
  - key: Enter
    wait: pull.guide(974)
    hold: 1.0
  - chapter: Guided Review
    click: guide.step(2)
    wait: guide.step.active(1)
    caption: "Guided Review walks through complex changes step by step."
    hold: 1.4
  - click: guide.step(3)
    wait: guide.step.active(2)
    hold: 1.4
  - chapter: Docs Diff
    key: D
    wait: pull.on(Docs)
    caption: "Press D to review changed Markdown documents rendered cleanly."
    hold: 2.3
  - chapter: Code Changes
    key: G
    wait: pull.on(Changes)
    caption: "Press G for Changes, and L to switch Split and Unified diffs."
    hold: 1.4
  - key: L
    wait: diff.layout(unified)
    hold: 1.2
  - key: L
    wait: diff.layout(split)
    hold: 1.3
---
# Pull Requests, Guided Reviews, and Rendered Diffs

## Purpose

A focused ~22-second feature clip showcasing Metabrowser’s GitHub pull request workflow:
Pulls list & stacks (`P`), `#` Quick Search, multi-step Guided Review (`R`), rendered
Docs diffs (`D`), and syntax-highlighted Changes (`G`) with instant Split / Unified
layout switching (`L`).

## Regenerate

```shell
make demo-check
make demo DEMO=pulls-macos-frame
make demo-render DEMO=pulls-macos-frame
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
