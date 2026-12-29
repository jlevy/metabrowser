---
# Feature clip 2: Repository Pulse (L), Activity feed (Y), Contributors (C), and
# Commits graph and local diffs (H).
format: vidtk/v1.0
title: "Metabrowser: repository pulse, activity, contributors, and Git history"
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
  backdrop: mist
  padding: 36
  badges_position: bottom-left
  badges_size: large
  captions: false
  chapters: false
  title: false
  callout_surface: glass
  callout_position: lower-right
  callout_size: medium
  callout_fade: 0.75
  accent: "#9C62D5"
  title_bar_mark: ../assets/mb-titlebar-mark.svg
  title_bar_mark_height: 13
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
tail: 0.5
warmup:
  reload: false
  timeout: 60
  steps:
    - key: L
      wait: pulse.ready
    - key: Y
      wait: activity.ready
    - key: C
      wait: contributors.ready
    - key: H
      wait: commits.listed
    - click: commit.row(1)
      wait: commit.shows(1)
    - key: "0"
      wait: home
steps:
  - chapter: Intro
    callout:
      image: ../../../images/metabrowser-icon.png
      image_height: 144
      wordmark: Metabrowser
      title: Pulse, activity, contributors, and Git history
      body: |-
        Commit cadence and repository totals
        Unified timeline of commits and pull requests
        Contributor activity and top directories
        Local Git commit graph and syntax-highlighted diffs
      surface: backdrop
      position: center
      size: medium
      fade_in: 0
      fade_out: 0.85
    hold: 2.3
  - chapter: Pulse
    key: L
    wait: pulse.ready
    callout:
      title: Repository pulse
      body: Press L for commit cadence, change trends, and repository totals.
      seconds: 2.2
    hold: 1.8
  - scroll: { over: preview.pane, by: 460, duration: 1.0, move_pointer: false }
    hold: 1.4
  - chapter: Activity
    key: Y
    wait: activity.ready
    callout:
      title: Unified activity feed
      body: Press Y to follow recent commits and pull requests in one timeline.
      seconds: 2.2
    hold: 1.7
  - scroll: { over: preview.pane, by: 360, duration: 0.9, move_pointer: false }
    hold: 1.2
  - chapter: Contributors
    key: C
    wait: contributors.ready
    callout:
      title: Contributors and code areas
      body: Press C for author sparklines, recent activity, and top directories.
      seconds: 2.2
    hold: 2.3
  - chapter: Commits
    key: H
    wait: commits.listed
    callout:
      title: Git graph and local diffs
      body: Press H to browse the commit graph and open syntax-highlighted diffs.
      seconds: 2.2
    hold: 1.1
  - click: commit.row(1)
    wait: commit.shows(1)
    hold: 1.4
  - scroll: { over: preview.pane, by: 420, duration: 1.0, move_pointer: false }
    hold: 1.4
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
# Repository Pulse, Activity, Contributors, and Git History

## Purpose

A focused feature clip showing Metabrowser’s repository telemetry and local Git history
views: Pulse (`L`), Activity (`Y`), Contributors (`C`), and Commits (`H`) with inline
syntax-highlighted diffs.

## Regenerate

```shell
make demo-check
make demo DEMO=pulse-macos-frame
make demo-render DEMO=pulse-macos-frame
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
