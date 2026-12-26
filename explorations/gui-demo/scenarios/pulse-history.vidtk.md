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
pointer: { seed: 13 }
typing: { seed: 29 }
captions: { min_seconds: 2.2, fade: 0.2 }
hygiene:
  allow:
    - text: "Joshua Levy"
      reason: the repository's public Git commit author, not the operator's account
    - text: "joshua@cal.berkeley.edu"
      reason: the repository's public Git author email in commit history, not private data
lead_in: 0.4
tail: 0.8
steps:
  - chapter: Pulse
    key: L
    wait: pulse.ready
    caption: "Press L for Repository Pulse: cadence, KPIs, and trends."
    hold: 1.6
  - scroll: { over: preview.pane, by: 460, duration: 1.0, move_pointer: false }
    hold: 1.3
  - chapter: Activity
    key: Y
    wait: activity.ready
    caption: "Press Y for a unified Activity feed of commits and pull requests."
    hold: 1.6
  - scroll: { over: preview.pane, by: 360, duration: 0.9, move_pointer: false }
    hold: 1.1
  - chapter: Contributors
    key: C
    wait: contributors.ready
    caption: "Press C for Contributors, commit sparklines, and code areas."
    hold: 2.3
  - chapter: Commits
    key: H
    wait: commits.listed
    caption: "Press H for the Git commit graph and instant commit diffs."
    hold: 1.0
  - click: commit.row(1)
    wait: commit.shows(1)
    hold: 1.4
  - scroll: { over: preview.pane, by: 420, duration: 1.0, move_pointer: false }
    hold: 1.3
---
# Repository Pulse, Activity, Contributors, and Git History

## Purpose

A focused ~20-second feature clip showcasing Metabrowser’s repository intelligence and
Git history views: Pulse (`L`), Activity (`Y`), Contributors (`C`), and Commits (`H`)
with inline commit diffs.

## Regenerate

```shell
make demo-check
make demo DEMO=pulse-macos-frame
make demo-render DEMO=pulse-macos-frame
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
