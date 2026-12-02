---
# The quick click-through: the overview and its tooltips, the README, a few files, Quick
# Search, and pull request #974 and its Changes.
# The research brief's first scenario, with the holds a 20 to 40 s video needs and the
# changes gui-demo's spike found necessary (../README.md, "Research Record").
#
# Every key is in docs/keyboard-shortcuts.md, and a letter means its key pressed alone.
# Every target and wait is a name in targets.yaml. `hold` is the only timed pause.
# The keys are vidtk's scenario envelope (`vidtk schema`): its settings at the top level,
# and the page, target map, and steps beside them.
title: "Metabrowser in 30 seconds"
# The demo server's address, which demo.mjs sets once `metab` serves the corpus: this
# repository, cloned at HEAD into the demo home (corpus.mjs).
url: $METABROWSER_DEMO_URL
# As written, the README take: the whole native window, its macOS title bar and border
# included, edge to edge with no margin, chapter, badges, or captions. demo.mjs's DEMOS
# names the other runs of this file, such as `quick-chrome`.
video:
  backend: macos
  camera: { frame: true }
  overlays: false
  scale: 2
  # The README's encodes, the owner's choice of 2026-12-02 over vidtk's defaults: the
  # animated WebP at the capture's 60 fps, quality 90, 1200 px wide; the GIF fallback at
  # 50 fps; and the reduced-motion still from the first frame.
  webp: { fps: 60, quality: 90, width: 1200 }
  gif: { fps: 50 }
  still: { at: 0 }
# How `make demo-prepare` names the README demo's set and where its declaration goes: the
# release assets `metabrowser-demo-<set id>.{webp,gif,png,mp4,json}`, and the committed
# declaration `images/metabrowser-demo.json` (docs/development.md, "Publishing a Demo From
# a Release"). The image's alt text is the title.
publish: { name: metabrowser-demo, declaration: images/metabrowser-demo.json }
window: { width: 1200, height: 820, theme: light }
targets: targets.yaml
pointer: { seed: 7 }
typing: { seed: 21 }
captions: { min_seconds: 2.5 }
hygiene:
  allow:
    # The corpus's pyproject.toml, open from the Files chapter to the Quick Search, lists
    # this entry as both its author and its maintainer.
    - text: '{ name="Joshua Levy", email="joshua@cal.berkeley.edu" }'
      reason: the repository's public authorship, in its own pyproject.toml, not the operator's account
lead_in: 0.8
tail: 1.2
steps:
  - chapter: Overview
    caption: "A folder opens on an overview of what is in it."
    hold: 1.0
  # The pointer rests on a file type's count in the legend, then on a folder of the
  # treemap; each shows its tooltip.
  - hover: overview.type(python)
    wait: tooltip.shows(files)
    caption: "Hover for counts and sizes, by type and by folder."
    hold: 1.0
  - hover: overview.cell(src/)
    wait: tooltip.shows(src)
    hold: 1.1
  - chapter: README
    click: tree.row(README.md)
    wait: preview.shows(README.md)
    caption: "Markdown reads as a document."
    hold: 0.5
  - scroll: { over: preview.pane, by: 700 }
    hold: 0.3
  - scroll: { over: preview.pane, by: 700 }
    hold: 0.6
  - chapter: Files
    click: tree.row(pyproject.toml)
    wait: preview.shows(pyproject.toml)
    caption: "A click opens any file, with its syntax colored."
    hold: 1.0
  # From here on the keyboard works, so the pointer moves off the tree, whose rows show a
  # tooltip under a resting pointer.
  - hover: preview.rest
    hold: 0.2
  # The zoom is on the search while it is typed and eases out on Enter, so the file that
  # opens is seen whole, from its top.
  - chapter: Quick Search
    key: T
    wait: palette.open
    caption: "T finds any file by a few letters of its name."
    zoom: { to: palette.dialog, scale: 1.4 }
    hold: 0.3
  - type: browsing-hist
    wait: palette.searched(browsing-history.md)
    hold: 0.7
  - key: Enter
    wait: preview.shows(docs/browsing-history.md)
    zoom: out
    hold: 1.2
  # P lands on the top pull request, so the pane shows a page, not a prompt to choose one.
  - chapter: Pull requests
    key: P
    wait: pulls.landed
    caption: "P opens the pull requests; # finds one by number."
    hold: 1.0
  # A fixed, merged pull request, opened by number, so every take shows the same one. The
  # newest row of the list changes from day to day.
  - key: "#" # Quick Search with the pull request prefix entered
    wait: palette.ready
    hold: 0.1
  - type: "974"
    wait: "palette.selected(#974)"
    # A reader looks at the match before Enter, and the page it opens is warmed meanwhile
    # (Quick Search's `pickPull`), so it draws its guide at once.
    hold: 0.5
  - key: Enter
    wait: pull.header(974)
    hold: 1.0
  - key: G # Changes
    wait: pull.on(Changes)
    caption: "G shows what it changes."
    hold: 1.8
---
# Metabrowser in 30 Seconds

## Purpose

The quick click-through is the first demo video of Metabrowser, about 30 seconds: a
viewer with no context should leave knowing that it summarizes a folder, reads Markdown
as a document, opens any file with a click, finds a file by a few letters, and opens a
repository’s pull requests and their changes.
It is meant for the project’s README and for sharing as a short clip, so it must read at
a glance with the sound off: every point is a caption, and every caption stays up long
enough to read.

## What Each Part Shows

- **Overview.** The app opens on a folder overview.
  The pointer rests on the Python count in the file-type legend, then on the src/ folder
  in the treemap, and each shows its tooltip.
- **README.** A click opens README.md, and two scrolls read down through it.
- **Files.** A click opens pyproject.toml, source with its syntax colored.
  The pointer then moves off the tree, because from there on only the keyboard is used
  and a resting pointer over the tree shows a tooltip.
- **Quick Search.** `T` and a few letters find a file anywhere.
  The zoom is on the search while it is typed and eases out on `Enter`, so the file that
  matched is seen whole as it opens.
- **Pull requests.** `P` lists the repository’s pull requests and opens the top one, so
  the pane shows a page from the start; `#` with a number opens another.
  Pull request 974 is fixed and merged, so every take shows the same page, whereas the
  newest row of the list changes from day to day.
  `G` shows its changes.

## Editing the Script

Edit only the YAML between the `---` lines; vidtk never reads this text.

- A step is one action, then a wait for the page to be ready, then a hold.
  Add or remove steps freely.
  `vidtk schema` prints every field, and [the adapter’s README](../README.md) says how
  this repository uses them.
- Every key used is in `docs/keyboard-shortcuts.md`, and a letter means that key pressed
  alone.
- Every target and wait is a name in [targets.yaml](targets.yaml).
  If the interface changed and a selector broke, fix it there, not here.
- `hold` is the only timed pause.
  Lengthen a hold to give a caption more time; a caption’s minimum is
  `captions.min_seconds`.
- To change how the video is filmed (backend, camera, window frame), edit `video`.
  `--set` on the command overrides any setting for one run, and `demo.mjs`’s `DEMOS`
  names each run this repository makes.

## Regenerate

```shell
make demo-check
make demo DEMO=quick-macos-frame
make demo DEMO=quick-chrome
```

The first checks every scenario offline; the others set up the demo home, serve it, and
make, render, and verify the video through `vendor/vidtk`, into
`attic/gui-demo/quick-macos-frame/` and `attic/gui-demo/quick-chrome/`.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
