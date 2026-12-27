---
# Feature clip 3: Pulls tab (P), # Quick Search, multi-step Guided Review (R),
# PR Commits & single-commit diff (M), Rendered Docs diff (D), Code Changes (G) with
# Split / Unified toggle (L), and native GitHub Issues (I) with Metadata Rail.
format: vidtk/v1.0
title: "Metabrowser: pull requests, guided reviews, commits, and issues"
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
pointer: { seed: 17 }
typing: { seed: 31 }
hygiene:
  allow:
    - text: "Joshua Levy"
      reason: the repository's public GitHub pull-request author, not the operator's account
lead_in: 0
tail: 0.9
steps:
  - chapter: Intro
    callout:
      eyebrow: GITHUB WORKFLOW
      title: Pull requests, commits, and issues
      body: Guided reviews, per-commit diffs, rendered docs, and native issue timelines.
      surface: backdrop
      position: center
      size: large
      fade_in: 0
      fade_out: 0.45
    hold: 1.9
  - chapter: Pulls
    key: P
    wait: pulls.landed
    callout:
      title: Pull Requests & Stacks
      body: Press P to browse PRs, stacks, and file summaries with zero waiting.
      seconds: 2.0
    hold: 2.1
  - chapter: Quick Search
    key: "#"
    wait: palette.ready
    hold: 0.35
  - type: "974"
    wait: "palette.selected(#974)"
    hold: 0.45
  - key: Enter
    wait: pull.guide(974)
    hold: 0.9
  - chapter: Guided Review
    click: guide.step(2)
    wait: guide.step.active(1)
    callout:
      title: Step-by-Step Guided Review
      body: Navigate structured review steps alongside the metadata rail.
      seconds: 2.1
    hold: 1.5
  - click: guide.step(3)
    wait: guide.step.active(2)
    hold: 1.3
  - chapter: PR Commits
    key: M
    wait: pull.commits.ready
    callout:
      title: Commit-by-Commit Diffs
      body: Press M to inspect every commit in a pull request and open its diff.
      seconds: 2.1
    hold: 1.6
  - click: pull.commit.row(1)
    wait: pull.commit.detail
    hold: 1.7
  - chapter: Docs Diff
    key: D
    wait: pull.on(Docs)
    callout:
      title: Rendered Markdown Diffs
      body: Press D to review prose and spec changes rendered cleanly.
      seconds: 2.0
    hold: 2.1
  - chapter: Code Changes
    key: G
    wait: pull.on(Changes)
    hold: 0.7
  - click: diff.type
    wait: diff.type.open
    hold: 0.35
  - click: diff.type.preset(family:javascript)
    wait: diff.type.on(family:javascript)
    hold: 0.3
  - click: diff.type
    wait: diff.type.closed
    callout:
      title: Instant Split & Unified Diffs
      body: Filter by file type and press L to switch Split and Unified code diffs.
      seconds: 2.1
    hold: 1.2
  - key: L
    wait: diff.layout(unified)
    hold: 1.2
  - key: L
    wait: diff.layout(split)
    hold: 1.2
  - chapter: Issues
    callout:
      eyebrow: GITHUB ISSUES
      title: Native issues and timelines
      body: Browse issues offline with unified timelines and metadata rails.
      surface: scrim
      position: center
      size: large
      seconds: 1.6
    hold: 1.6
  - key: I
    wait: issues.listed
    hold: 1.2
  - click: issues.row(1)
    wait: issue.page.ready
    hold: 2.0
---
# Pull Requests, Guided Reviews, PR Commits, and Issues

## Purpose

A focused ~27-second feature clip showcasing Metabrowser’s full GitHub workflow: Pulls
list & stacks (`P`), `#` Quick Search, multi-step Guided Review (`R`) with the right
Metadata Rail, PR Commits (`M`) with single-commit diffs, rendered Docs diffs (`D`),
code Changes (`G`) with Split/Unified toggling (`L`), and the new native Issues tab
(`I`) with an overlaid scrim section title.

## Regenerate

```shell
make demo-check
make demo DEMO=pulls-macos-frame
make demo-render DEMO=pulls-macos-frame
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
