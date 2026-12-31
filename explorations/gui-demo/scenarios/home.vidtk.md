---
# A screenshot of the app's home, the repository's own overview, in the macOS app's
# window with its frame. A still, not a video: demo.mjs's DEMOS asks vidtk for the still
# (`--still`), written under attic/gui-demo, which git ignores, so a retake overwrites no
# tracked file.
format: vidtk/v1.0
title: "Metabrowser"
url: $METABROWSER_DEMO_URL
video:
  backend: macos
  camera: { frame: true }
  scale: 2
window: { width: 1280, height: 1100, theme: light }
targets: targets.yaml
pointer: { seed: 3 }
typing: { seed: 5 }
hygiene:
  allow:
    - text: "Joshua Levy"
      reason: the repository's public Git commit author in Overview's Top Contributors card, not the operator's account
lead_in: 0.5
tail: 0.3
steps:
  # Down far enough that the treemap sits near the top, with the top of the README below
  # it.
  - scroll: { over: preview.pane, by: 280 }
    hold: 0.8
  # The pointer leaves the content, so nothing in the still shows a hover.
  - hover: preview.rest
    hold: 1.0
---
# The Home Screenshot

## Purpose

A still of what Metabrowser opens on, made with one command so it can be retaken at any
time: the repository’s own home, its file overview and treemap, with the README rendered
below them, in the macOS app’s window with its title bar.

It is written under `attic/gui-demo/`, not `images/`: which picture leads the project’s
README is decided apart from this adapter, and a retake must not overwrite a tracked
image. To use a retake there, copy the PNG into `images/` and commit it.

## Refresh It

The corpus is this repository at HEAD, so a retake shows what is committed:

```shell
make demo DEMO=home-macos-frame
```

It films the native app and writes the still beside the take, under
`attic/gui-demo/home-macos-frame/`.

## Editing the Script

- `window` sets how much of the page is in view, and the scroll how far down the page
  the picture starts. Keep the treemap and the top of the README in view.
- `vidtk schema` prints every field, and `video.still` among the settings chooses the
  still’s moment and width.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
