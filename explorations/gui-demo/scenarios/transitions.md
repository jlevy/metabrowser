---
title: Transitions, for the camera comparison
softschema:
  contract: metabrowser.guidemo:Scenario/v1
  schema: scenario.schema.yaml
  envelope: scenario
  status: enforced
scenario:
  # The two transitions experiment 2 films with each camera: the navigation pane's slide,
  # a 180 ms move of the whole main pane (styles.css, `--motion-reveal`), and Quick Search
  # opening, which has no animation. Both keys are in docs/keyboard-shortcuts.md.
  title: "Transitions, for the camera comparison"
  video:
    backend: chrome
    camera: jpeg
    output: transitions-chrome
  target:
    open: $DEMO_CORPUS
    window: { width: 1200, height: 820, scale: 2, theme: light }
  targets: targets.yaml
  pointer: { seed: 7 }
  typing: { seed: 21 }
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
Experiment 2 and the native-camera experiments film it with each camera to learn whether
the camera shows motion faithfully, so its steps are chosen for what moves on screen,
not for what a viewer would learn.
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
second. The `label` of a step is how the experiments find it in a take, and
`core/cadence.mjs` reads the sliding steps by that label, so rename a label only
together with its reader.
Targets and waits are names in [targets.yaml](targets.yaml); the field reference is
[the format reference](README.md).

## Regenerate

```shell
node explorations/gui-demo/make.mjs explorations/gui-demo/scenarios/transitions.md --check
node explorations/gui-demo/make.mjs explorations/gui-demo/scenarios/transitions.md
```

The second films with the scenario’s own camera and writes
`attic/gui-demo/transitions-chrome.mp4`; the experiments pass `--camera` to compare
cameras.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
