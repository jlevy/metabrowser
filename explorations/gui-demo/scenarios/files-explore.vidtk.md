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
pointer: { seed: 11 }
typing: { seed: 23 }
captions: { min_seconds: 2.2, fade: 0.2 }
hygiene:
  allow:
    - text: "Joshua Levy"
      reason: the repository's public Git commit author in Overview's Top Contributors card, not the operator's account
lead_in: 0.4
tail: 0.8
steps:
  - chapter: Treemap
    key: M
    wait: treemap.ready
    caption: "Press M for an interactive treemap scaled by files or bytes."
    hold: 0.8
  - click: overview.metric(size)
    wait: overview.metric.on(size)
    hold: 0.9
  - hover: overview.cell(src/)
    wait: tooltip.shows(src)
    hold: 1.1
  - chapter: Grouping
    click: filter.group
    wait: filter.group.open
    caption: "Group the file tree by age to spot recent activity."
    hold: 0.35
  - click: filter.group.option(age)
    wait: tree.grouped
    hold: 1.6
  - key: "0"
    wait: home
    hold: 0.35
  - chapter: Structured Data
    click: tree.row(biome.json)
    wait: preview.shows(biome.json)
    caption: "Inspect JSON and YAML as structured Values or an interactive Tree."
    hold: 1.1
  - key: V
    wait: view.on(tree)
    hold: 1.3
  - chapter: Distraction-Free Docs
    key: T
    wait: palette.open
    caption: "Read Markdown with Mermaid diagrams in distraction-free mode."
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
    hold: 1.8
---
# Files, Treemap, Structured Data, and Rich Docs

## Purpose

A focused ~20-second feature clip demonstrating Metabrowser’s local repository browsing:
Files/Bytes rollups, full interactive Treemap (`M`), tree grouping by recency,
structured JSON (`Values` and `Tree`), and distraction-free Mermaid Markdown reading
(`\`).

## Regenerate

```shell
make demo-check
make demo DEMO=files-macos-frame
make demo-render DEMO=files-macos-frame
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
