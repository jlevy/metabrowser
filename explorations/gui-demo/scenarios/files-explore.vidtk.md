---
# Feature clip 1: Folder Overview (Files/Bytes), full Treemap (M), Group by Age,
# Structured JSON (Values/Tree), and distraction-free Mermaid Markdown (\).
format: vidtk/v1.0
title: "Metabrowser: files, treemap, structured data, and rich docs"
url: $METABROWSER_DEMO_URL
video:
  backend: macos
  camera: { frame: true }
  overlays: true
  scale: 2
  hold_end: 1.5
  webp: { fps: 15, quality: 76, compression_level: 6, width: 1200 }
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
window: { width: 1200, height: 820, theme: light }
targets: targets.yaml
pointer: { seed: 11 }
typing: { seed: 23 }
hygiene:
  allow:
    - text: "Joshua Levy"
      reason: the repository's public Git commit author in Overview's Top Contributors card, not the operator's account
lead_in: 0
tail: 0.8
steps:
  - chapter: Intro
    callout:
      eyebrow: FILES & DOCS
      title: Explore code, data, and diagrams
      body: Interactive treemaps, recency grouping, structured JSON, and distraction-free reading.
      surface: backdrop
      position: center
      size: large
      fade_in: 0
      fade_out: 0.45
    hold: 1.9
  - chapter: Treemap
    key: M
    wait: treemap.ready
    callout:
      title: Visual Treemap
      body: Press M and switch between file count and byte size.
      seconds: 2.1
    hold: 0.9
  - click: overview.metric(size)
    wait: overview.metric.on(size)
    hold: 0.9
  - hover: overview.cell(src/)
    wait: tooltip.shows(src)
    hold: 1.2
  - chapter: Grouping
    click: filter.group
    wait: filter.group.open
    hold: 0.35
  - click: filter.group.option(age)
    wait: tree.grouped
    callout:
      title: Group by Recency
      body: Spot what changed today, this week, or this month at a glance.
      seconds: 2.0
    hold: 2.1
  - key: "0"
    wait: home
    hold: 0.35
  - chapter: Structured Data
    click: tree.row(biome.json)
    wait: preview.shows(biome.json)
    callout:
      title: Structured Data Views
      body: Inspect JSON and YAML as formatted Values or press V for a Tree.
      seconds: 2.2
    hold: 1.1
  - key: V
    wait: view.on(tree)
    hold: 1.4
  - chapter: Distraction-Free Docs
    key: T
    wait: palette.open
    hold: 0.25
  - type: diff-syntax-highlighting
    wait: palette.searched(plan-2026-08-24-diff-syntax-highlighting-and-layouts.md)
    hold: 0.4
  - key: Enter
    wait: diagram.rendered(docs/project/specs/done/plan-2026-08-24-diff-syntax-highlighting-and-layouts.md)
    hold: 0.5
  - key: "\\"
    wait: nav.hidden
    hold: 0.5
  - click: doc.toc(Design)
    wait: settled
    callout:
      title: Distraction-Free Reading
      body: Press \ to collapse the sidebar and jump straight to live Mermaid diagrams.
      seconds: 2.2
    hold: 2.3
---
# Files, Treemap, Structured Data, and Rich Docs

## Purpose

A focused ~22-second feature clip demonstrating Metabrowser’s local repository browsing:
Files/Bytes rollups, full interactive Treemap (`M`), tree grouping by recency,
structured JSON (`Values` and `Tree`), and distraction-free Mermaid Markdown reading
(`\`) with prominent lower-middle keystroke badges and translucent frosted callouts.

## Regenerate

```shell
make demo-check
make demo DEMO=files-macos-frame
make demo-render DEMO=files-macos-frame
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
