---
# Feature clip 2: Repository Pulse (L), Activity feed (Y), Contributors (C), and
# Commits graph & inline diff (H).
format: vidtk/v1.0
title: "Metabrowser: repository pulse, activity, contributors, and Git history"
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
pointer: { seed: 13 }
typing: { seed: 29 }
hygiene:
  allow:
    - text: "Joshua Levy"
      reason: the repository's public Git commit author, not the operator's account
    - text: "joshua@cal.berkeley.edu"
      reason: the repository's public Git author email in commit history, not private data
lead_in: 0
tail: 0.8
steps:
  - chapter: Intro
    callout:
      eyebrow: REPOSITORY INTELLIGENCE
      title: Pulse, activity, and Git history
      body: Commit cadence, unified activity feeds, contributor sparklines, and instant diffs.
      surface: backdrop
      position: center
      size: large
      fade_in: 0
      fade_out: 0.45
    hold: 1.9
  - chapter: Pulse
    key: L
    wait: pulse.ready
    callout:
      title: Repository Pulse
      body: Press L for commit velocity, change trends, and repository KPIs.
      seconds: 2.1
    hold: 1.8
  - scroll: { over: preview.pane, by: 460, duration: 1.0, move_pointer: false }
    hold: 1.4
  - chapter: Activity
    key: Y
    wait: activity.ready
    callout:
      title: Unified Activity Feed
      body: Press Y to follow recent commits and pull requests in one timeline.
      seconds: 2.0
    hold: 1.7
  - scroll: { over: preview.pane, by: 360, duration: 0.9, move_pointer: false }
    hold: 1.2
  - chapter: Contributors
    key: C
    wait: contributors.ready
    callout:
      title: Contributors & Code Areas
      body: Press C for author sparklines, recency, and top directories.
      seconds: 2.1
    hold: 2.3
  - chapter: Commits
    key: H
    wait: commits.listed
    callout:
      title: Git Graph & Inline Diffs
      body: Press H to walk the commit graph with instant syntax-highlighted diffs.
      seconds: 2.1
    hold: 1.1
  - click: commit.row(1)
    wait: commit.shows(1)
    hold: 1.4
  - scroll: { over: preview.pane, by: 420, duration: 1.0, move_pointer: false }
    hold: 1.4
---
# Repository Pulse, Activity, Contributors, and Git History

## Purpose

A focused ~22-second feature clip showcasing Metabrowser’s repository intelligence and
Git history views: Pulse (`L`), Activity (`Y`), Contributors (`C`), and Commits (`H`)
with inline commit diffs, prominent lower-middle keystroke badges, and translucent
frosted callouts.

## Regenerate

```shell
make demo-check
make demo DEMO=pulse-macos-frame
make demo-render DEMO=pulse-macos-frame
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
