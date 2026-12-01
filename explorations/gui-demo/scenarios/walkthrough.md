---
title: A walk through Metabrowser
softschema:
  contract: metabrowser.guidemo:Scenario/v1
  schema: scenario.schema.yaml
  envelope: scenario
  status: enforced
scenario:
  title: "A walk through Metabrowser"
  video:
    backend: chrome
    camera: jpeg
    output: walkthrough-chrome
  target:
    open: $DEMO_CORPUS
    window: { width: 1200, height: 820, scale: 2, theme: light }
  targets: targets.yaml
  pointer: { seed: 11 }
  typing: { seed: 23 }
  captions: { min_seconds: 2.5 }
  lead_in: 0.8
  tail: 1.5
  steps:
    - chapter: A folder
      caption: "A folder opens on an overview of what is in it."
      hold: 2.4
    - key: M # Treemap
      wait: view.on(treemap)
      caption: "M maps where its space goes."
      hold: 2.6
    - key: O # Overview
      wait: view.on(overview)
      hold: 0.6
    - chapter: Files
      click: tree.row(docs)
      wait: tree.open(docs)
      caption: "The tree opens folders and files with a click."
      hold: 0.4
    - click: tree.row(docs/keyboard-shortcuts.md)
      wait: preview.shows(docs/keyboard-shortcuts.md)
      hold: 1.2
    - scroll: { over: preview.pane, by: 640 }
      caption: "Markdown is shown as a document, ready to read."
      hold: 1.8
    # From here on the keyboard works, so the pointer leaves the tree, whose rows show a
    # tooltip under a resting pointer.
    - hover: preview.rest
      hold: 0.3
    - key: S # Source
      wait: view.on(source)
      caption: "S shows the source beside it."
      hold: 2.2
    - chapter: Quick Search
      key: T
      wait: palette.open
      caption: "T finds any file by a few letters of its name."
      zoom: { to: palette.dialog, scale: 1.4 }
      hold: 0.5
    - type: browsing-hist
      wait: palette.selected(browsing-history.md)
    - key: Enter
      wait: preview.shows(docs/browsing-history.md)
      zoom: out
      hold: 1.6
    - chapter: History
      key: H # Commits
      wait: commits.listed
      caption: "H shows the repository's history as a graph."
      hold: 1.8
    - click: commit.row(1)
      wait: commit.shows(1)
      caption: "A commit opens with its message and what it changed."
      hold: 2.6
    - hover: preview.rest
      hold: 0.3
    - chapter: Pull requests
      key: P
      wait: pulls.listed
      caption: "P lists the repository's pull requests."
      hold: 1.4
    - key: "#" # Quick Search with the pull request prefix entered
      wait: palette.ready
      caption: "# finds one by its number or title."
      hold: 0.3
    - type: "974"
      wait: "palette.selected(#974)"
    - key: Enter
      wait: pull.header(974)
      hold: 1.8
    - key: C # Conversation
      wait: pull.on(Conversation)
      caption: "C reads the conversation."
      hold: 2.4
    - key: G # Changes
      wait: pull.on(Changes)
      caption: "G shows the changes, documents rendered."
      hold: 1.6
    - scroll: { over: preview.pane, by: 900 }
      hold: 1.8
    - chapter: Reading
      key: "\\" # hide the navigation pane
      wait: nav.hidden
      caption: "\\ hides the navigation pane for room to read."
      hold: 2.0
    - key: "\\" # show it again
      wait: nav.shown
      hold: 0.8
    - chapter: Home
      key: "0"
      wait: home
      caption: "0 goes home."
      hold: 1.6
---
# A Walk Through Metabrowser

## Purpose

The walkthrough is the longer of the two demo videos, about a minute and a half, for a
viewer who has decided to look closer: someone reading the project’s documentation or
deciding whether to install it.
Where the [quick click-through](quick.md) shows that Metabrowser browses files and pull
requests, this one shows each part long enough to see what it is for: a folder’s
overview and treemap, a rendered document and its source, Quick Search, the commit
history, a pull request’s conversation and changes, and the pane that hides for reading.
Like the quick video it must read with the sound off, so each point has a caption.

## What Each Part Shows

- **A folder.** The overview a folder opens on, then the treemap (`M`), which sizes each
  folder by the space it uses.
- **Files.** The pointer opens a folder and a Markdown file in the tree; a scroll shows
  the document rendered, and `S` shows its source.
  The pointer then rests off the tree, since only the keyboard is used from there.
- **Quick Search.** `T` and a few letters find a file anywhere in the repository.
- **History.** `H` shows the commit graph, and a click opens a commit.
  The corpus is this checkout’s HEAD, so the commit at place 1 is the one before it.
- **Pull requests.** `P` lists them, and `#` with a number opens merged pull request
  974, which never changes.
  `C` shows its conversation and `G` its changes, scrolled to show a rendered document
  diff.
- **Reading.** Backslash slides the navigation pane away and back.
- **Home.** `0` returns to the start.

## Editing the Script

Edit only the YAML between the `---` lines; the program never reads this text.
[The format reference](README.md) explains every field.
Every target and wait is a name in [targets.yaml](targets.yaml): fix a broken selector
there, not here. Lengthen a `hold` to give a caption more time.
To film the native app instead, set `video.backend` to `macos`, or pass
`--backend macos` for one run; `--frame` adds the window’s macOS title bar.

## Regenerate

```shell
node explorations/gui-demo/make.mjs explorations/gui-demo/scenarios/walkthrough.md --check
node explorations/gui-demo/make.mjs explorations/gui-demo/scenarios/walkthrough.md
node explorations/gui-demo/make.mjs explorations/gui-demo/scenarios/walkthrough.md --backend macos --frame --out walkthrough-macos-frame
```

The first validates the script; the second films, renders, and verifies the Chrome video
into `attic/gui-demo/walkthrough-chrome.mp4`; the third films the native app in its
window.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
