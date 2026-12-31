---
# Feature clip 1: Folder Overview (Files/Bytes), full Treemap (M), Group by Age,
# Structured JSON (Values/Tree), and distraction-free Markdown with math and Mermaid (\).
format: vidtk/v1.0
title: "Metabrowser: files, treemap, structured data, and Markdown docs"
url: $METABROWSER_DEMO_URL
video:
  backend: macos
  camera: { frame: true }
  overlays: true
  scale: 2
  hold_end: 1.5
  webp: { fps: 10, quality: 76, compression_level: 6, width: 1200 }
  still: { at: 0 }
stage:
  style: studio
  badges_size: large
  captions: false
  chapters: false
  callout_fade: 0.75
  accent: "#9C62D5"
  title_bar_mark: ../assets/mb-titlebar-mark.svg
window: { width: 1200, height: 820, theme: light }
targets: targets.yaml
pointer: { seed: 11 }
typing: { seed: 23 }
hygiene:
  allow:
    - text: "Joshua Levy"
      reason: the repository's public Git commit author in Overview's Top Contributors card, not the operator's account
lead_in: 0
tail: 0.5
warmup:
  reload: false
  timeout: 60
  steps:
    - key: M
      wait: treemap.ready
    - click: tree.row(biome.json)
      wait: preview.shows(biome.json)
    - key: V
      wait: view.on(tree)
    - key: A
      wait: view.on(table)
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
      title: Files, treemaps, structured data, and docs
      body: |-
        Directory treemaps by file count and byte size
        File-tree grouping by recency
        Values and Tree views for JSON and YAML
        Markdown with tables, LaTeX math, and Mermaid diagrams
      surface: backdrop
      position: center
      size: medium
      fade_in: 0
      fade_out: 0.85
    hold: 2.3
  - chapter: Treemap
    key: M
    wait: treemap.ready
    callout:
      title: Directory treemap
      body: Press M to open the treemap and switch between file count and byte size.
      seconds: 2.2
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
      title: Group by recency
      body: Group the file tree by age to see what changed today, this week, or this month.
      seconds: 2.2
    hold: 2.1
  - key: "0"
    wait: home
    hold: 0.35
  - chapter: Structured Data
    click: tree.row(biome.json)
    wait: preview.shows(biome.json)
    callout:
      title: Structured data views
      body: View JSON and YAML as formatted Values, or press V for a Tree view.
      seconds: 2.3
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
      title: Full-featured Markdown
      body: Press \ to hide the sidebar and read tables, LaTeX math, and Mermaid diagrams.
      seconds: 2.4
    hold: 2.3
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
# Files, Treemap, Structured Data, and Markdown Docs

## Purpose

A focused feature clip demonstrating Metabrowser’s local repository browsing:
Files/Bytes rollups, full interactive Treemap (`M`), tree grouping by recency,
structured JSON (`Values` and `Tree`), and distraction-free Markdown reading (`\`) with
tables, LaTeX math, and Mermaid diagrams.

## Regenerate

```shell
make demo-check
make demo DEMO=files-macos-frame
make demo-render DEMO=files-macos-frame
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
