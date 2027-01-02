---
# Feature clip 3: Pulls tab (P), # Quick Search, multi-step Guided Review (R),
# PR Commits and single-commit diff (M), Rendered Docs diff (D), Code Changes (G) with
# Split / Unified toggle (L), and local GitHub Issues (I) with Metadata Rail.
format: vidtk/v1.0
title: "Metabrowser: pull requests, guided reviews, commits, and issues"
url: $METABROWSER_DEMO_URL
video:
  backend: macos
  camera: { frame: true }
  overlays: true
  scale: 2
  hold_end: 1.5
  webp: { fps: 8, quality: 76, compression_level: 6, width: 1200 }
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
pointer: { seed: 17 }
typing: { seed: 31 }
hygiene:
  allow:
    - text: "Joshua Levy"
      reason: the repository's public GitHub pull-request author, not the operator's account
lead_in: 0
tail: 0.5
warmup:
  reload: false
  timeout: 60
  steps:
    - key: P
      wait: pulls.landed
    - click: pulls.filter(all)
      wait: pulls.filter.on(all)
    - scroll: { over: nav.pane, by: 740, duration: 0.2, move_pointer: false }
    - click: pulls.stack.overview(1416)
      wait: stack.ready
    - click: pulls.number(1425)
      wait: pull.header(1425)
    - scroll: { over: nav.pane, by: -740, duration: 0.2, move_pointer: false }
    - key: "#"
      wait: palette.ready
    - type: "974"
      wait: "palette.selected(#974)"
    - key: Enter
      wait: pull.guide(974)
    - click: guide.step(2)
      wait: guide.step.active(1)
    - click: guide.step(3)
      wait: guide.step.active(2)
    - click: guide.step(1)
      wait: guide.ready
    - key: M
      wait: pull.commits.ready
    - key: D
      wait: pull.on(Docs)
    - key: G
      wait: pull.on(Changes)
    - key: I
      wait: issues.listed
    - click: issues.row(1)
      wait: issue.page.ready
    - key: "0"
      wait: home
steps:
  - chapter: Intro
    callout:
      image: ../../../images/metabrowser-icon.png
      image_height: 144
      wordmark: Metabrowser
      title: Pull requests, guided reviews, and issues
      body: |-
        Cached GitHub PRs and PR stacks offline
        Step-by-step guided reviews with metadata rails
        Per-commit diffs, rendered docs diffs, and Split or Unified views
        Local GitHub issue timelines
      surface: backdrop
      position: center
      size: medium
      fade_in: 0
      fade_out: 0.85
    hold: 2.3
  - chapter: Pulls
    key: P
    wait: pulls.landed
    callout:
      title: Pull requests and native stacks
      body: Press P to browse cached GitHub PRs and full native GitHub stacked PRs.
      seconds: 2.2
    hold: 1.4
  - click: pulls.filter(all)
    wait: pulls.filter.on(all)
    hold: 0.7
  - scroll: { over: nav.pane, by: 740, duration: 0.9, move_pointer: false }
    hold: 0.4
  - chapter: Stacked PRs
    click: pulls.stack.overview(1416)
    wait: stack.ready
    callout:
      title: Native GitHub stacked PRs
      body: Open Stack Overview to inspect every layer in a stack and its combined diff.
      seconds: 2.3
    hold: 1.2
  - click: stack.members.toggle
    wait: stack.members.open
    hold: 1.0
  - scroll: { over: preview.pane, by: 420, duration: 0.85, move_pointer: false }
    hold: 0.8
  - click: pulls.number(1425)
    wait: pull.header(1425)
    hold: 1.0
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
      title: Step-by-step guided review
      body: Walk through structured review steps beside the pull request metadata rail.
      seconds: 2.3
    hold: 1.5
  - click: guide.step(3)
    wait: guide.step.active(2)
    hold: 1.3
  - chapter: PR Commits
    key: M
    wait: pull.commits.ready
    callout:
      title: Commit-by-commit diffs
      body: Press M to inspect each commit in a pull request and open its diff.
      seconds: 2.2
    hold: 1.6
  - click: pull.commit.row(1)
    wait: pull.commit.detail
    hold: 1.7
  - chapter: Docs Diff
    key: D
    wait: pull.on(Docs)
    callout:
      title: Rendered Markdown diffs
      body: Press D to review prose and documentation changes rendered inline.
      seconds: 2.2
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
      title: Split and Unified diffs
      body: Filter changed files by type and press L to switch Split and Unified layouts.
      seconds: 2.3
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
      title: Local issues and timelines
      body: Browse GitHub issues offline with full timelines and metadata rails.
      surface: scrim
      position: center
      size: medium
      seconds: 1.8
    hold: 1.8
  - key: I
    wait: issues.listed
    hold: 1.2
  - click: issues.row(1)
    wait: issue.page.ready
    hold: 1.9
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
# Pull Requests, Guided Reviews, PR Commits, and Issues

## Purpose

A focused feature clip showing Metabrowser’s GitHub workflow: cached Pulls list and
stacks (`P`), `#` Quick Search, multi-step Guided Review (`R`) with the right Metadata
Rail, PR Commits (`M`) with single-commit diffs, rendered Docs diffs (`D`), code Changes
(`G`) with Split/Unified toggling (`L`), and local GitHub Issues (`I`).

## Regenerate

```shell
make demo-check
make demo DEMO=pulls-macos-frame
make demo-render DEMO=pulls-macos-frame
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
