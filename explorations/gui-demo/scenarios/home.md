---
title: Metabrowser
softschema:
  contract: metabrowser.guidemo:Scenario/v1
  schema: scenario.schema.yaml
  envelope: scenario
  status: enforced
scenario:
  # The README's screenshot: the app's home, the repository's own overview, in the macOS
  # app's window with its frame. A still, not a video: `video.still` is where it goes.
  title: "Metabrowser"
  video:
    backend: macos
    frame: true
    output: home-macos-frame
    still: images/screenshot-home.png
  target:
    open: $DEMO_CORPUS # this repository at HEAD (corpus.mjs)
    window: { width: 1280, height: 1100, scale: 2, theme: light }
  targets: targets.yaml
  pointer: { seed: 3 }
  typing: { seed: 5 }
  lead_in: 0.5
  tail: 0.3
  steps:
    # Down far enough that the treemap sits near the top and the README below it shows
    # the top of its own screenshot.
    - scroll: { over: preview.pane, by: 280 }
      hold: 0.8
    # The pointer leaves the content, so nothing in the still shows a hover.
    - hover: preview.rest
      hold: 1.0
---
# The README’s Screenshot

## Purpose

The screenshot at the top of the project’s README is a still made by this toolkit, so it
can be retaken at any time with one command.
It shows what Metabrowser opens on: the repository’s own home, its file overview and
treemap, with the README rendered below them, in the macOS app’s window with its title
bar, corners, and shadow, on a transparent background.

The README shows this screenshot, and the screenshot shows the README, so the picture
contains itself: the top of the README’s screenshot is in view under the treemap.
Each retake nests the one before it a level deeper.

## Refresh It

The corpus is this repository at HEAD, so a retake shows what is committed:

```shell
node explorations/gui-demo/make.mjs explorations/gui-demo/scenarios/home.md
```

It films the native app, writes `images/screenshot-home.png`, and checks it.
Commit the new image and run it again to bring the nested copy up to date; after two or
three rounds the nesting is deeper than a pixel shows.

## Editing the Script

- `target.window` sets how much of the page is in view, and the scroll how far down the
  page the picture starts.
  Keep the treemap and the top of the README’s screenshot in view.
- `video.still` is the PNG written, a path from the repository’s root; the format is in
  [the format reference](README.md).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
