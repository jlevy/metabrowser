---
# The two transitions gui-demo's camera experiments filmed with each camera: the
# navigation pane's slide, a 180 ms move of the whole main pane (styles.css,
# `--motion-reveal`), and Quick Search opening, which has no animation. Both keys are in
# docs/reference-keyboard-shortcuts.md.
format: vidtk/v1.0
title: "Transitions, for the camera comparison"
url: $METABROWSER_DEMO_URL
# As written, Chrome's screencast with JPEG frames, as experiment 2 filmed it; demo.mjs's
# DEMOS also runs it on the macOS window camera (`transitions-macos`).
video:
  backend: chrome
  camera: { name: auto, format: jpeg }
  scale: 2
window: { width: 1200, height: 820, theme: light }
targets: targets.yaml
pointer: { seed: 7 }
typing: { seed: 21 }
hygiene:
  allow:
    - text: "Joshua Levy"
      reason: the repository's public Git commit author in Overview's Top Contributors card, not the operator's account
lead_in: 0.3
tail: 0.3
steps:
  - label: hide
    key: "\\" # hide the navigation pane
    wait: nav.hidden
    hold: 0.5
  - label: show
    key: "\\" # show it again
    wait: nav.shown
    hold: 0.5
  - label: palette
    key: T # Quick Search
    wait: palette.open
    hold: 0.5
  - key: Escape
    wait: palette.closed
    hold: 0.3
---
# Transitions for the Camera Comparison

## Purpose

This is not a demo for viewers.
gui-demo’s experiment 2 and its native-camera experiments filmed it with each camera to
learn whether the camera shows motion faithfully, so its steps are chosen for what moves
on screen, not for what a viewer would learn.
It has no captions, no chapters, and almost no lead-in or tail, so nothing is on screen
but the app.

## What Each Part Shows

- **hide and show.**
  `\` slides the navigation pane away and back: a 180 ms move of the whole main pane (`--motion-reveal`in`styles.css`).
  It is the one transition with real animation.
- **palette.** `T` opens Quick Search and `Escape` closes it.
  Neither animates, so it is the control: a camera that smears it is adding the smear.

## Editing the Script

Keep the steps short and the holds long enough for a camera to settle, about half a
second. The `label` of a step is how a take’s receipt and vidtk’s cadence check find it,
so rename a label only together with its reader.
Targets and waits are names in [targets.yaml](targets.yaml); `vidtk schema` prints every
field.

## Regenerate

```shell
make demo-check
make demo DEMO=transitions-chrome
make demo DEMO=transitions-macos
```

Each films with its own backend’s camera and writes under `attic/gui-demo/` in a folder
named after the demo.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
