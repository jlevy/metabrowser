---
# Standalone performance click-walk transition auditor scenario.
# Purely for transition latency, frame-delay, busy-frame, and missed-prefetch measurement
# (no marketing captions, no drop-in titles, no slow video render by default).
format: vidtk/v1.0
title: "Metabrowser: performance click-walk transition audit"
url: $METABROWSER_CLICK_AUDIT_URL
video:
  backend: chrome
  camera: { name: auto, frame: false }
  overlays: false
  scale: 1
window: { width: 1280, height: 860, theme: light }
targets: click-audit-targets.yaml
pointer: { seed: 7, fitts_a: 0.03, fitts_b: 0.02, jitter: 0 }
typing: { seed: 11, wpm: 250, jitter: 0 }
lead_in: 1.5
hold: 0.25
tail: 0.3
wait: { timeout: 30 }
audit:
  ignore:
    - "^data:"
    - "^/api/health(?:\\?|$)"
    - "^/api/event-log/client(?:\\?|$)"
steps:
  # --- Nav tabs (1st click + revisit) ---
  - label: nav.commits.first
    click: nav.tab(git)
    wait: commits.listed
  - label: nav.files.return1
    click: nav.tab(files)
    wait: nav.files.ready
  - label: nav.commits.revisit
    click: nav.tab(git)
    wait: commits.listed
  - label: nav.pulls.first
    click: nav.tab(pulls)
    wait: pulls.landed
  - label: nav.files.return2
    click: nav.tab(files)
    wait: nav.files.ready
  - label: nav.pulls.revisit
    click: nav.tab(pulls)
    wait: pulls.landed
  - label: nav.issues.first
    click: nav.tab(issues)
    wait: issues.listed
  - label: nav.files.return3
    click: nav.tab(files)
    wait: nav.files.ready
  - label: nav.issues.revisit
    click: nav.tab(issues)
    wait: issues.listed
  - label: nav.home
    click: nav.home
    wait: home

  # --- Folder view tabs (1st click + revisit) ---
  - label: folder.treemap.first
    click: view.tab(treemap)
    wait: treemap.ready
  - label: folder.pulse.first
    click: view.tab(pulse)
    wait: pulse.ready
  - label: folder.activity.first
    click: view.tab(activity)
    wait: activity.ready
  - label: folder.contributors.first
    click: view.tab(contributors)
    wait: contributors.ready
  - label: folder.overview.revisit
    click: view.tab(overview)
    wait: view.on(overview)
  - label: folder.treemap.revisit
    click: view.tab(treemap)
    wait: treemap.ready
  - label: folder.pulse.revisit
    click: view.tab(pulse)
    wait: pulse.ready

  # --- File clicks & file view tabs ---
  - label: file.md.first
    click: tree.row(README.md)
    wait: preview.shows(README.md)
  - label: file.md.source
    click: view.tab(source)
    wait: view.on(source)
  - label: file.md.rendered.revisit
    click: view.tab(rendered)
    wait: view.on(rendered)
  - label: file.json.first
    click: tree.row(biome.json)
    wait: preview.shows(biome.json)
  - label: file.json.source
    click: view.tab(source)
    wait: view.on(source)
  - label: file.json.structured.revisit
    click: view.tab(table)
    wait: view.on(table)
  - label: file.code.first
    click: tree.row(Makefile)
    wait: preview.shows(Makefile)
  - label: file.md.revisit
    click: tree.row(README.md)
    wait: preview.shows(README.md)

  # --- Commits switching ---
  - label: commits.open
    click: nav.tab(git)
    wait: commits.listed
  - label: commits.row1
    click: commit.row(1)
    wait: commit.shows(1)
  - label: commits.row2
    click: commit.row(2)
    wait: commit.shows(2)
  - label: commits.row3
    click: commit.row(3)
    wait: commit.shows(3)
  - label: commits.row1.revisit
    click: commit.row(1)
    wait: commit.shows(1)

  # --- Pull requests & all 6 sub-tabs (GitHub suite) ---
  - label: pulls.open
    click: nav.tab(pulls)
    wait: pulls.landed
  - label: pulls.pull1.open
    click: pulls.row(1)
    wait: pull.ready
  - label: pulls.pull1.guided
    click: pull.tab(Guided Review)
    wait: pull.on(Guided Review)
  - label: pulls.pull1.conversation
    click: pull.tab(Conversation)
    wait: pull.on(Conversation)
  - label: pulls.pull1.commits
    click: pull.tab(Commits)
    wait: pull.on(Commits)
  - label: pulls.pull1.docs
    click: pull.tab(Docs)
    wait: pull.on(Docs)
  - label: pulls.pull1.files
    click: pull.tab(Changes)
    wait: pull.on(Changes)
  - label: pulls.pull1.checks
    click: pull.tab(Checks)
    wait: pull.on(Checks)
  - label: pulls.pull1.conversation.revisit
    click: pull.tab(Conversation)
    wait: pull.on(Conversation)
  - label: pulls.pull1.files.revisit
    click: pull.tab(Changes)
    wait: pull.on(Changes)
  - label: pulls.pull2.open
    click: pulls.row(2)
    wait: pull.ready
  - label: pulls.pull1.revisit
    click: pulls.row(1)
    wait: pull.ready

  # --- Stacks & 3 sub-tabs (GitHub suite when stacks present) ---
  - label: stacks.open
    click: stack.row(1)
    wait: stack.ready
  - label: stacks.docs
    click: stack.tab(Docs)
    wait: stack.on(Docs)
  - label: stacks.changes
    click: stack.tab(Changes)
    wait: stack.on(Changes)
  - label: stacks.guided.revisit
    click: stack.tab(Guided Review)
    wait: stack.on(Guided Review)

  # --- Issues switching (GitHub suite when issues present) ---
  - label: issues.open
    click: nav.tab(issues)
    wait: issues.listed
  - label: issues.row1
    click: issues.row(1)
    wait: issue.ready
  - label: issues.row2
    click: issues.row(2)
    wait: issue.ready
  - label: issues.row1.revisit
    click: issues.row(1)
    wait: issue.ready

  # --- Shell chrome ---
  - label: chrome.palette.open
    key: T
    wait: palette.open
  - label: chrome.palette.close
    key: Escape
    wait: palette.closed
  - label: chrome.settings.open
    click: settings.btn
    wait: settings.open
  - label: chrome.settings.close
    click: settings.btn
    wait: settings.closed
---
# Performance Click-Walk Transition Audit

## Purpose

A standalone, performance-only `vidtk/v1.0` scenario for measuring real-time UI
transition latency, captured frame counts, visible busy and blank frames, and post-click
network fetches across Metabrowser’s navigation tabs, folder views, file views, commit
switching, pull requests, stacks, issues, and shell chrome.

It is decoupled from `explorations/gui-demo/` and omits marketing titles, callouts, and
default video delivery.

## Usage

Validate offline:

```shell
node explorations/performance-loop/click-audit.mjs --check
```

Run the local suite against a repository checkout (defaulting to
`.bench/perf-review-corpus` when present, or the current repository):

```shell
node explorations/performance-loop/click-audit.mjs --suite local
```

Run against an already-running server or with cached GitHub data:

```shell
node explorations/performance-loop/click-audit.mjs --url http://127.0.0.1:8080 --suite all
node explorations/performance-loop/click-audit.mjs --suite github --github-cache ~/.cache/metabrowser
```

Compare baseline and candidate reports:

```shell
node explorations/performance-loop/click-audit.mjs --compare <baseline.json> <candidate.json>
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
