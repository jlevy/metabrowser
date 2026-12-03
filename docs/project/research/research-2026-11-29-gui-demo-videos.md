# Research: Scripted Demo Videos of the Metabrowser GUI

**Date:** 2026-11-29 (last updated 2026-11-30)

**Author:** Claude (agent), for the Metabrowser maintainer

**Status:** Complete, and built.
The toolkit in [explorations/gui-demo](../../../explorations/gui-demo/README.md)
implements this design on headless Chrome and in a native macOS host.
Its README records the spike’s measurements and what they changed: the native backend
needs no permission, ScreenCaptureKit films the host’s own window with no grant, and
scenarios are SoftSchema records.

## Overview

Metabrowser needs demo videos that regenerate from a script: a short click-through and a
longer captioned walkthrough, of the native macOS app where possible.
fdu already does this for terminals with
[cli-animate](https://github.com/jlevy/fdu/blob/main/packages/cli-animate/README.md).
The end goal is one toolkit for terminal, web, and GUI demos, in which cli-animate’s
terminal pipeline is one backend.

This brief reads cli-animate and Metabrowser’s own automation code, surveys how others
film GUIs, runs three small probes, and answers ten design questions.

The recommendation, in short:

- **Record real, composite later.** A take drives the real app with trusted input in
  real time and films it without a cursor, keeping an event track on the camera’s clock.
  A frame-stepped HTML stage then adds the cursor, click ripples, key badges, captions,
  and zoom.
- **Two backends, one scenario.** Chrome over raw CDP, and the app’s WebKit through a
  host that injects `NSEvent`s in-process and is filmed by ScreenCaptureKit.
- **No tour mode and no automation surface in release builds.**
- **Share code with fdu by extracting cli-animate into its own repository as the
  toolkit**, after a spike in `explorations/gui-demo/` proves the seams.

## Questions to Answer

1. Truth versus polish: real speed, trimmed real time, or deterministic frame stepping?
2. Capture: which camera, native and web?
3. Input and cursor: real or synthetic?
4. Targeting and waiting: how do scripts survive UI changes?
5. Script format: what does a scenario look like?
6. Reproducible content: what is filmed, and how is it kept clean?
7. Reuse and packaging: one toolkit, and where does the compositor live?
8. Verification: what is the GUI analogue of cli-animate’s `verify`?
9. Should the app be scriptable from within?
10. Should one scenario drive both a Chrome backend and a native backend?

[Design Answers](#design-answers) answers each, and its first table maps them.

## Scope

In scope: scripted, regenerable video of Metabrowser in Chrome and in the macOS app; the
architecture of a shared toolkit; code sharing with fdu; a spike plan.

Out of scope: voice-over, music, an editing interface, Windows and Linux capture, and
hosted demo products except as contrast.

Nothing was built.
Three probes ran on one machine: macOS 26.5, Xcode 26.6, Google Chrome
152, Node 24. No probe used ScreenCaptureKit at run time, because that raises a
permission prompt, so every ScreenCaptureKit claim here comes from Apple’s documentation
and SDK headers, not from measurement.

## Findings

### The fdu Baseline and What Transfers

cli-animate records a scripted terminal session for real inside
`asciinema rec --headless`, then renders video by seeking an xterm.js stage page frame
by frame on the recording’s clock.
Its research measured why: VHS, filming in real time, produced 25 fps when 60 was asked
for, shortened 14 s of script to 10.2 s, and slowed the filmed program from 200 ms to
278 ms.

The pipeline has two halves, and only one of them is terminal-specific.
The take (driver, PTY, cast) is.
The render (stage, master, deliveries, verify) is not.

| Piece | File in `packages/cli-animate/` | Transfers | Note |
| --- | --- | --- | --- |
| Scenario loading and validation | `src/scenario.ts` | Shape yes, steps no | YAML, zod `strictObject`, errors that name the field, and path and variable expansion carry over. `run`, `comment`, `before`, `during`, and `stop_after` are terminal verbs |
| Typing model and seeded generator | `src/typing.ts` | Yes | Types text into Quick Search as it types commands. A pointer-movement model is the missing sibling |
| Encoding profiles | `src/profiles.ts` | Yes, unchanged | Lossless RGB master, `web` with explicit BT.709 and a pinned level, `gif`. By its level table a 2400x1640 window at 60 fps needs level 5.1, and a 1x delivery fits 4.0 (my arithmetic from `H264_LEVELS`) |
| Capture once, deliver many | `src/render.ts` | Loop yes, launcher no | Seek, screenshot, pipe PNG to ffmpeg, reuse a frame when nothing changed. It launches Chromium through playwright-core, using seven calls |
| Frame-exact check | `src/verify.ts` | Principle and frame math yes | Expected change frames from an event list against observed ones from ffmpeg. The event list changes meaning |
| Stage page | `stage/stage.html` | Contract yes, content no | `window.stage = { size, duration, eventTimes, seek(t) }` and `mode=play` or `capture` generalize. xterm.js is one kind of source layer |
| Receipts | `src/record.ts`, `src/render.ts` | Yes | Per-step measured time beside the video is what makes a speed claim checkable |
| Cast, driver, PTY recording | `src/cast.ts`, `driver.ts`, `record.ts` | No | The terminal backend |
| Fonts, server, tools, atomic writes, CLI, `doctor`, `--json`, skill | `src/fonts.ts`, `server.ts`, `tools.ts`, `fsutil.ts`, `src/cli/` | Yes | Caption fonts need the same pinned-by-hash treatment |

The package was laid out for extraction: its README says nothing in it depends on fdu
except the example scenarios.
Its plan lists GUI capture as a non-goal and captions, keystroke overlays, auto-zoom,
and dead-time compression as follow-ups.
Those follow-ups are the compositor this brief needs, so building them once serves both.

### Prior Art by Category

**Browser automation recorders film in real time and encode badly.** Playwright’s
`recordVideo` scales video to fit 800x800 by default and finalizes it when the context
closes. Its encoder arguments are fixed at VP8, 1 Mbit/s, realtime, one thread; the
request to change them was closed in May 2026 as a duplicate.
Playwright 1.59 added `page.screencast`, which hands JPEG frames to a callback and can
draw action annotations, a pointer, chapters, and HTML overlays into the page while it
records; its video frame rate defaults to 25. One developer who built on it measured an
87 s session becoming about 65 s of video until frames were placed by wall-clock time,
and found that frames arrive once per repaint at a variable rate.
Puppeteer’s screencast needs ffmpeg and defaults to 30 fps WebM. Cypress records one
video per spec in `cypress run` only.
None of them keeps an input-event track beside the video.

**Deterministic frame stepping exists only in a special Chromium.**
`HeadlessExperimental.beginFrame` renders one frame per call, and the protocol says it
is supported only in headless mode with begin-frame control.
puppeteer-capture’s README says it is exclusive to `chrome-headless-shell`, is not in
`--headless=new`, and lists Linux and Windows.
HeyGen’s write-up says the flag set works on Linux and that Chrome on macOS and Windows
crashes or misbehaves under it, so they fall back to screenshots there.
PostHog pairs `beginFrame` with overridden page clocks; before that, the same recording
sometimes produced videos of different lengths.
`Emulation.setVirtualTimePolicy` is the other lever: it replaces the page’s clock, and
one policy stops the clock while a fetch is pending.

**A crop of 2026 tools scripts web demos on Playwright.** Argo (MIT) runs Playwright
scripts with a scenes manifest, records through `page.screencast`, injects a
pseudo-cursor and overlays into the page at record time, and applies zoom afterwards
with ffmpeg; its README links Chromium’s capture-quality issue.
TourCast, DemoForge, demo-machine, and demo.dev appeared in search results with the same
shape (a YAML or script input, a synthetic cursor, zoom on clicks); I did not read their
sources. All are web-only, and all draw the cursor because browser automation moves no
real one.

**Programmatic video frameworks are compositors, not cameras.** Remotion, HyperFrames,
and Motion Canvas render seekable web compositions frame by frame, as cli-animate does.
The fdu brief already weighed them: larger dependency trees for what a small stage does,
and Remotion’s company license.
HyperFrames extracts a source video’s frames to images before compositing, which is the
right way to put captured footage under a seekable stage.

**ScreenCaptureKit is the macOS camera.** Apple describes it as GPU-backed with lower
CPU overhead than earlier capture methods, delivering up to the display’s native
resolution and frame rate.
The facts that matter here:

- A single-window filter always delivers the window’s full content, even when it is
  occluded or off screen, and pauses when it is minimized.
- A single-window filter leaves out child and pop-up windows.
  A display filter with included applications includes them, new windows too.
- The cursor is optional (`showsCursor`), and macOS 15 added `showMouseClicks`.
- Each frame carries a status (complete or idle), dirty rectangles, a content rectangle
  and scale, and a display time, which the SDK header defines as the mach absolute time
  the window server displayed the frame.
- Capture needs Screen Recording consent.
  Press reports from 2024 say macOS 15 asks again monthly, for ScreenCaptureKit apps
  too; I did not check macOS 26.

OBS’s ScreenCaptureKit path halved its CPU use against its older window capture, by
Apple’s account, and OBS is scriptable over obs-websocket, but it is a live compositor
with no event track.
`screencapture -v` records a display or rectangle, with `-k` to show clicks; its man
page lists no window-following video, frame rate, or timestamps.

**OS-level input takes over the machine.** `CGEvent` posting, Accessibility actions,
AppleScript’s System Events, Hammerspoon’s `hs.eventtap`, and Keyboard Maestro
synthesize input at the session level.
Screenize, an open-source recorder, asks for Screen Recording, Input Monitoring, and
Accessibility to do its job.
That `CGEvent` posting needs an Accessibility grant is widely reported in Apple’s
developer forums; I saw those threads only as search summaries.
Xcode 15’s test reports replay a video of a UI test with its events on a scrubber.
Appium’s mac2 driver is built on XCTest and records the screen with ffmpeg at 15 fps by
default, or through XCTest at 24. Reports conflict on whether XCUITest reaches elements
inside a `WKWebView`; treat it as unreliable.

**Nothing drives a `WKWebView` from outside its app.** `isInspectable` lets Safari’s
Develop menu attach; WebKit’s announcement offers no automation protocol.
Tauri’s documentation says macOS has no `WKWebView` driver tool, and its macOS answer is
a WebDriver server embedded in the app.
The practical route is a bridge inside the process.

**Polished recorders work from a pointer track.** Screen Studio generates zooms from
recorded click positions.
Its guide, as quoted in search results I could not open directly, says it records with
the cursor hidden and re-adds it from mouse position data, which is what lets it smooth
and resize the cursor.
Screenize does the same in the open: a spring camera that follows the cursor, click
ripples, and shortcut badges, all derived from tracked cursor, click, and key events.
Cap offers zooms and backgrounds in an editor.
I did not read Kap, FocuSee, or Tella.
Every one of these effects is a function of frames, pointer samples, clicks, and keys.
A scripted driver has that track for free, and more exactly than a recorder that must
eavesdrop for it.

**Interactive demo builders are a different product.** Arcade, Supademo, and Storylane
capture screenshots, video, or an HTML snapshot and add hotspots, by their own
comparisons. The output is a hosted replay of a snapshot, not the product running.

**Release videos of known projects are not documented.** One search found no account of
how Raycast, Linear, Zed, or Warp make theirs.
VS Code ships a Screencast Mode that circles clicks and shows keystrokes inside the app,
which is precedent for Metabrowser’s own Shift reveal appearing in a demo.

**The simulator analogue.** `simctl io <device> recordVideo` records a device’s display,
prints “Recording started” once the first frame is processed, and finalizes on SIGINT. A
window camera tool should have the same shape: a start handshake, a stop signal, and a
file.

### Metabrowser’s Existing Hooks

- **A raw CDP session with no dependencies:**
  [chrome-session.mjs](../../../tests/dom/chrome-session.mjs) launches headless Chrome
  and gives `send`, `on`, `evaluate`, and `waitFor`.
- **Trusted input and per-frame region tracking over CDP:**
  [transitions-recorder.mjs](../../../explorations/performance-loop/transitions-recorder.mjs)
  dispatches mouse and key events, names the regions of the shell by selector
  (`REGIONS`), and records each region’s box per frame on the page clock.
- **A host for the app’s own web view:**
  [WebKitDriver.swift](../../../apps/macos/webkit-gate/driver/WebKitDriver.swift) is a
  SwiftPM target that no product ships.
  It builds the app’s web view class from the app’s configuration in a fixed 1200x820
  window, injects scripts, turns off window occlusion detection, and already synthesizes
  native drags.
- **A coarse channel into the real app:** `metab TARGET --present --open-in app` opens a
  folder, file, repository, or pull request in the installed app.
  `make run FOLDER=path` launches the development build with
  `METABROWSER_RECORD_RECENT=0`.
- **Inspection in DEBUG builds:**
  [FolderPage.swift](../../../apps/macos/Sources/Metabrowser/FolderPage.swift) sets
  `isInspectable` in DEBUG, or by a default in any build.
- **Readiness signals in the page:** `#preview-pane` carries `aria-busy` and
  `data-preview-pending-claim` while a navigation is pending, `#tab-files` carries
  `aria-busy`, the shown view is `#preview-pane > [data-active-view="true"]`, and
  loading placeholders are `.mb-delayed-loading` and `.spinner`
  ([app.js](../../../src/metabrowser/static/app.js)).
- **No key handler checks `isTrusted`.** Its one use is in
  [perf.js](../../../src/metabrowser/static/perf.js), which counts trusted input for
  interaction metrics.
- **A built-in key overlay:** holding Shift shows every live key on its control
  ([key-reveal.js](../../../src/metabrowser/static/key-reveal.js)).
- **Offline pull requests:**
  [fetched pull requests stay readable offline](../../reference-plugin-github.md#offline-and-cached-reading),
  and the cache directory can be redirected.

### What the Probes Showed

| Probe | Result |
| --- | --- |
| Swift type-check of a ScreenCaptureKit stream, a single-window and an app filter, `SCScreenshotManager`, `NSEvent` synthesis, and `takeSnapshot` | Compiles against the macOS 26 SDK. It proves the API shape and nothing about behaviour |
| CDP input in headless Chrome 152 | Mouse move, click, and key events arrive with `isTrusted` true, and `:hover` applies |
| CDP capture in headless Chrome 152 | A PNG screenshot at 2560x1600 took 84 ms on a trivial page. A screencast delivered 61 frames in 1.2 s, with gaps from 1 to 49 ms |
| Virtual time in headless Chrome 152 | Stepping 50 ms at a time moved a one-second linear CSS transition about 100 px a step, within one 60 Hz frame of exact. One screenshot after the animation ended timed out |
| `beginFrame` in stock Chrome 152 | Not found, with and without `--enable-begin-frame-control` |
| `NSEvent`s handed to a `WKWebView` in a window never shown, from a process that never activates | `mousedown`, `click`, and `keydown` arrive with `isTrusted` true, with no Accessibility grant. Mouse moves and hover did not register, and the key inserted no text. The page reported `visibilityState` hidden and ran one animation frame |

The last row has two lessons.
In-process events are trusted, so an in-app driver needs no permission and moves no real
cursor. A hidden window is not a film set: the window must be on screen, and probably
key, for hover, typing, and animation frames.

## Key Insights

- **The split that made cli-animate honest applies to GUIs, moved one step.** A
  terminal’s take is a text stream that can be re-rendered exactly.
  A GUI’s take is pixels, so the camera must run during the take.
  What can still be deferred is everything drawn on top.
- **Determinism belongs in the compositor, not the take.** Stepping a GUI on a virtual
  clock is possible only in Chrome, and it hides the latency the demo exists to show.
- **A scripted driver makes Screen Studio’s tricks cheap.** They need a pointer and
  event track. The driver generates that track instead of recovering it.
- **The camera should not be the app’s business.** A window camera films any macOS
  window: the app, a headed Chrome, a terminal.
  The driver is the per-app part.
- **In-process input changes the cost of filming the native app.** It removes the
  Accessibility grant and the hijacked mouse, which were the main reasons to settle for
  the browser.
- **Semantic targets are mostly there.** Metabrowser’s shell has stable attributes for
  tabs, tree rows, and view tabs.
  Pull request tabs have only a role and a label, which is enough.

## Design Answers

| # | Question | Answer |
| --- | --- | --- |
| 1 | Truth versus polish | Real app speed in real time. Holds may be shortened at render, declared in the receipt. Never time-scaled. No virtual clock in the take |
| 2 | Capture | ScreenCaptureKit window capture for native. CDP screencast or screenshots for headless Chrome, with ScreenCaptureKit on a headed Chrome as the alternative to measure |
| 3 | Input and cursor | Trusted input injected without the OS cursor: CDP in Chrome, in-process `NSEvent` in WebKit. The cursor is synthetic, composited from the track |
| 4 | Targeting and waiting | Named targets in one map per application, resolved by an injected helper. Waits on readiness signals, never sleeps |
| 5 | Script format | cli-animate’s YAML style with GUI verbs. Two examples below |
| 6 | Reproducible content | This repository cloned at a tag into a neutral path, a prefetched pull-request cache read offline, isolated configuration, fixed window, theme, and scale |
| 7 | Reuse and packaging | One toolkit with a shared core and three backends. The compositor is a cli-animate-style HTML stage in the core |
| 8 | Verification | Frame-exact change check on the composite, plus take checks: every wait resolved, effects appear within a bound, no hold shows a busy state, cursor on target, captions clear of targets |
| 9 | Self-scriptable app | Not in release builds, and no tour mode. First a host target that never ships; a DEBUG-only channel if the real window chrome must be filmed |
| 10 | Backends | One scenario, two backends, with `only:` guards for steps that need native chrome |

### 1. Truth Versus Polish

Show real speed in real time.
Metabrowser’s claim is that it is fast without effort, and a demo is evidence for that
only if the gap between a keypress and the result is the app’s own.

| Mode | Chrome | `WKWebView` | AppKit chrome |
| --- | --- | --- | --- |
| Real time | Yes | Yes | Yes |
| Real time with holds shortened at render | Yes | Yes | Yes |
| Deterministic stepping | Virtual time, within a frame for a CSS transition in the probe. `beginFrame` is not in stock Chrome | No virtual clock | No. Core Animation runs on the real clock |

Virtual time also misstates speed.
Under `pauseIfNetworkFetchesPending` the clock stops while a fetch is pending, so every
load would look instant.

The rule for the toolkit: the take is never time-scaled.
A render may cut frames inside a declared `hold` during which no captured frame changed,
and the receipt says how much was cut.
The typing and pointer models are seeded, so a regenerated take follows the same script
and path, though not the same frame timings.

The camera must not slow the app, which is what fdu found VHS doing.
The spike measures each step’s latency with the camera on and off, in back-to-back pairs
as this repository’s [WebKit gate](../architecture/arch-macos-app.md#measured-in-webkit)
compares engines.

### 2. Capture

| Camera | Fidelity | Frame rate and timing | Cost to the app | Permission |
| --- | --- | --- | --- | --- |
| ScreenCaptureKit, one window | Retina pixels, title bar and toolbar, shadow optional. No menus, popovers, or sheets | Up to the display’s rate, each frame stamped by the window server | Apple says low; unmeasured here | Screen Recording |
| ScreenCaptureKit, the app on a display | As above plus child windows | Same | Same | Screen Recording |
| `WKWebView.takeSnapshot` per frame | Web content only | Pulled by the app’s main thread, no display timestamp | Competes with the app | None |
| Core Animation rendering of the view | Expected to miss web content, which is drawn in another process. Not verified |  |  | None |
| CDP screencast | Page only, at any scale | About 60 fps with uneven gaps in the probe | Encodes inside the browser; unmeasured on a real page | None |
| CDP screenshot per step | Page only, lossless | 84 ms a frame in the probe, so not real time | Blocks between frames | None |
| `beginFrame` | Page only, exact | Deterministic | None, time is virtual | Needs `chrome-headless-shell`, not macOS in practice |

ScreenCaptureKit wins for native because it is the only camera that sees the real window
and stamps frames on a clock the driver shares: `NSEvent` timestamps and frame display
times are both mach time.
The driver logs input on that clock, and the stage places each captured frame at the
first output frame at or after its display time, which is cli-animate’s rule.

Menus and popovers need the application filter, cropped to the window’s surroundings.
The web pane’s popover and the title bar’s folder chooser are child windows.

Two costs are unmeasured: how the take is stored without loss while it runs, and what
that does to the app.
The candidates are ProRes 4444 through AVFoundation and lossless x264 through a pipe.
The frame status and dirty rectangles say which frames changed, so the change record
does not depend on a bit-exact encode.

### 3. Input and Cursor

| Channel | Trusted | Moves the real cursor | Permission | Notes |
| --- | --- | --- | --- | --- |
| `CGEvent` posting | Yes | Yes | Accessibility | Takes over the machine for the take |
| Accessibility actions | A press, not a pointer path | No | Accessibility | No hover, and web content is exposed unevenly |
| In-page `dispatchEvent` | No | No | None | Keys would work here, since nothing checks `isTrusted`, but `:hover`, focus, and text insertion do not follow synthetic events |
| CDP `Input.dispatch*` | Yes (probe) | No | None | Chrome only |
| In-process `NSEvent` | Yes for clicks and keys (probe) | No | None | Hover and typing need a visible key window; unverified |

Use the last two. Both exercise the same input path a person does and leave the user’s
pointer alone.

The cursor is synthetic.
The driver computes a seeded path to the target, dispatches mouse moves along it in real
time, and logs every sample; the stage draws the cursor at the logged position.
Hover highlights in the captured frames therefore agree with the drawn cursor.
The helper logs the CSS `cursor` under each sample so the stage picks the arrow, hand,
or I-beam. Click ripples and key badges are drawn from the same track, so they can be
restyled without a new take.

A take borrows the screen region and the keyboard focus for its length, and not the
pointer.

### 4. Targeting and Waiting

A scenario names targets; one map per application turns names into selectors:

```yaml
nav.tab:       '.nav-tab-bar .tab-btn[data-tab="$1"]'           # files, pulls, git
tree.row:      '#tab-files .tree-item[data-path="$1"]'
view.tab:      '#preview-pane > .tab-bar > .tab-btn[data-tab="$1"]'
palette.input: '.search-palette-overlay:not([hidden]) .search-palette-input'
pulls.row:     '.github-pulls-row'                              # nth
pull.tab:      { role: tab, name: $1, within: '#preview-pane > .pull-request-host' }
help.dialog:   '.help-dialog'
```

A UI change is then fixed in one file, and a missing target fails the take with its
name. Native chrome is targeted by accessibility role and title, or by menu path.

A helper script, injected at document start as the WebKit gate’s probe and the
transitions recorder are, resolves a target to a rectangle, scrolls it into view, and
answers waits. It ships in no product build.

Waits use signals the page already has:

| Wait | Signal |
| --- | --- |
| `preview.ready` | `#preview-pane` has no `aria-busy` and holds a `[data-active-view="true"]` child, with no region movement for a few frames |
| `tree.ready` | `#tab-files` has no `aria-busy` and no `.mb-delayed-loading` |
| `palette.open`, `palette.selected` | The overlay is not `hidden`; an option has `aria-selected="true"` |
| `pull.header` | `#preview-pane > .pull-request-host > .github-pull-header` exists |
| `settled` (default after any action) | The action’s region changed and then stayed still |

Where a signal is missing, add an attribute to the product as an ordinary change with a
test, not a wait in the script.

### 5. Script Format

The format keeps cli-animate’s conventions: YAML, strict validation, `label`, `hold`,
seeds, `lead_in`, and `tail`. The verbs are `open`, `click`, `hover`, `type`, `key`,
`scroll`, `wait`, `hold`, `chapter`, `caption`, `zoom`, and `menu`, with `only:` to
restrict a step to a backend and `before:` for hidden setup.

The quick click-through, about 30 s:

```yaml
title: "Metabrowser in 30 seconds"
target:
  backend: macos-webkit            # or chrome: the same steps run on both
  open: $DEMO_CORPUS               # this repository, cloned at a tag
  window: { width: 1200, height: 820, scale: 2, theme: light }
targets: targets.yaml
pointer: { seed: 7 }
typing: { seed: 21 }
steps:
  - chapter: Files
    hold: 1.0
  - click: tree.row(docs)
  - click: tree.row(docs/reference-keyboard-shortcuts.md)
    wait: preview.ready
    hold: 1.5
  - key: T                          # Quick Search
    wait: palette.open
  - type: browsing-hist
    wait: palette.selected
  - key: Enter
    wait: preview.ready
    hold: 1.2
  - chapter: Pull requests
  - key: P
    wait: pulls.row
  - click: pulls.row(1)
    wait: pull.header
  - key: G                          # Changes
    hold: 2.0
  - key: "0"                        # home
    hold: 1.0
```

The deep walkthrough, abridged, with captions and zoom:

```yaml
title: "A tour of Metabrowser"
target: { backend: macos-app, open: $DEMO_CORPUS, window: { width: 1280, height: 860, scale: 2 } }
captions: { position: auto, min_seconds: 2.5 }
steps:
  - chapter: Browse files
    caption: "Every folder opens with an Overview of its file types."
    hold: 2.5
  - key: M
    caption: "M shows the Treemap: where the bytes are."
    wait: preview.ready
  - click: tree.row(README.md)
    caption: "Markdown renders beside its source."
    wait: preview.ready
  - key: S
    hold: 1.5
  - key: V
  - chapter: Keyboard
  - key: { hold: Shift, seconds: 1.6 }
    caption: "Hold Shift to see each key on the control it reaches."
    zoom: { to: nav.pane, scale: 1.5 }
  - key: "?"
    wait: help.dialog
    hold: 2.5
  - key: Escape
  - chapter: History
  - key: H
  - key: J
  - key: Enter
    caption: "Each commit has its own page of per-file diffs."
  - key: L
    caption: "L switches Split and Unified."
  - chapter: Pull requests
  - key: "#"
    type: "search"
    wait: palette.selected
  - key: Enter
    wait: pull.header
  - click: pull.tab(Checks)
    caption: "Conversation, Changes, and Checks, online or from the cache."
  - only: macos-app
    click: { ax: { role: AXPopUpButton, in: titlebar } }
    caption: "In the app, the window's title is a folder chooser."
    hold: 2.0
  - key: "\\"
    caption: "Backslash hides the navigation pane."
  - key: "0"
```

Every key and selector above is in
[keyboard shortcuts](../../reference-keyboard-shortcuts.md) or the source files cited in
[Metabrowser’s Existing Hooks](#metabrowsers-existing-hooks).
Where focus lands after a tab key is not verified, which is why the quick scenario
clicks the first pull request instead of pressing `J`.

### 6. Reproducible Content

- **Corpus.** A clone of this repository at a release tag, in a directory named
  `metabrowser` under a neutral parent, since the window’s title is the folder’s short
  name.
- **Pull requests.** A setup step fetches a fixed list of pull requests into a demo
  cache with the network on.
  Takes then run offline against that cache.
- **Isolation.** `METABROWSER_CACHE_DIR`, `METABROWSER_CONFIG_DIR`, and
  `METABROWSER_STATE_DIR` point at demo directories, and `METABROWSER_RECORD_RECENT=0`
  keeps the take out of the user’s recents and the user’s recents out of the frame.
- **Look.** Fixed window size and scale, a theme set through the `metabrowser.themeMode`
  cookie or the emulated color scheme, default page zoom, and the fonts each engine
  ships.
- **Hygiene.** No URL bar: the app has none, and Chrome runs headless or as an app
  window. Each chapter, the helper dumps the visible text, the window title, and open
  menu titles, and `verify` fails on a denylist: the home directory, the user name, the
  host name, and any private repository name.
- **Known drift.** Relative ages ("3 days ago") change with the day.
  That is truthful, and it is why `verify` checks invariants instead of comparing pixels
  across runs.
- **Open point.** Avatars and other remote images on pull request pages may not load
  offline. The spike should look.

### 7. Reuse and Packaging

One toolkit, as the end goal states:

| Layer | Holds |
| --- | --- |
| Core | Scenario schema, the take format (frames plus a JSON-lines event track on one clock), typing and pointer models, the stage, profiles, master and deliveries, `verify`, receipts, CLI, `doctor`, skill |
| Terminal backend | asciinema driver and cast, the xterm.js source layer |
| Web backend | A raw CDP driver and CDP cameras |
| macOS backend | A window camera on ScreenCaptureKit, and a small driver protocol that an application’s host implements |
| In each application’s repository | Scenarios, the target map, corpus setup, and the host |

The compositor is a cli-animate-style HTML stage.
It shows captured frame *n* as an image, extracted from the take beforehand as
HyperFrames does, and draws the overlays as a pure function of time.
The renderer seeks it and screenshots it, reusing a frame when neither the footage nor
an overlay changed. This gives captions real typography and easing in CSS, keeps one
renderer for every backend, and costs a screenshot per changed frame.
ffmpeg’s filters could do the zoom, as Argo does, but not captions and a cursor with the
same control.

[Code Sharing with fdu’s cli-animate](#code-sharing-with-fdus-cli-animate) says where
the toolkit lives.

### 8. Verification

`make` should refuse a video that fails any of these:

1. **Every wait resolved.** No step fell back to a timeout.
2. **Input arrived.** The helper saw each injected event, trusted, at the logged time.
3. **Effects are prompt.** The first changed frame in a step’s region comes within a
   bound of its input. The bound is set from the spike’s measurements, per step kind.
4. **Holds show content.** In no frame of a `hold` is `aria-busy` set or a spinner or
   empty placeholder visible, from the helper’s per-frame log.
5. **The composite is frame-exact.** The lossless master changes exactly where a
   captured frame or an overlay changes, and nowhere else.
   This is cli-animate’s check with a wider event list.
6. **The cursor is on target.** At each click frame the cursor’s tip is inside the
   target’s logged rectangle.
7. **Captions behave.** No caption covers its target or the cursor, and each stays long
   enough to read.
8. **Hygiene.** The denylist scan from question 6 passes.
9. **The camera was light.** Step latencies in the take are within the accepted ratio of
   the same steps with the camera off.
10. **The delivery conforms.** ffprobe confirms the level and color tags, which
    cli-animate lists as a follow-up.

### 9. The Self-Scriptable App

| Approach | Verdict | Reason |
| --- | --- | --- |
| A JavaScript tour mode in the shell | No, for filming | Synthetic events are not what a person sends, hover and typing do not follow them, and native chrome is out of reach. As a product feature it would need a loading tier, a parity row, and a golden session. An onboarding tour is a separate product decision |
| AppleScript support | No | A scripting dictionary is a public contract with no consumer |
| Capture inside the app | No | The app would ask every user for Screen Recording to serve a developer tool |
| A host target that never ships | Yes, first | The WebKit gate’s driver is the precedent. A `drive` mode gives the app’s web view, configuration, and navigation policy with in-process input. It shows a plain title bar, not the app’s |
| A DEBUG-only automation channel in the app | Yes, if the real window is wanted | Compiled out of release, opened only by a launch argument, a Unix socket in a private directory. It carries `windows`, `evaluate`, `pointer`, `key`, and `menu`. The app is internal, so the channel changes with it |
| `metab --present` for `open` steps | Yes, already there | The supported way to hand the app a target |

Release builds get no new surface.
The channel is a developer tool like the WebKit driver, not a user-visible function, so
the [parity rule](../../../AGENTS.md#cli-and-functional-ui-parity) asks nothing of it.
It should be added only when a scenario needs the real window’s chrome, which is the
rule against speculative layers applied to tooling.

### 10. Backends

One scenario drives both.
The differences are real and belong in `only:` guards and in the video’s label:

- **Native chrome.** The title-bar folder chooser, menus, the web pane popover, and
  sheets exist only in the app.
- **Keys.** Single keys belong to the page on both.
  Command keys belong to the app’s menus in the app and to the browser in Chrome, so a
  scenario sends them only through `menu:`.
- **Rendering.** WebKit and Blink lay out text differently, so pixel sizes differ
  between the two videos.
- **Where each can run.** Chrome runs headless anywhere, including CI. The native
  backend needs a Mac with a display and a permission grant.

## Comparison Matrix

| Criterion | Playwright-style recorders | Chrome, virtual-time stepping | Chrome, real take plus stage | Native, in-process input plus ScreenCaptureKit plus stage | Native, OS-level input and real cursor | In-page tour mode |
| --- | --- | --- | --- | --- | --- | --- |
| Shows the macOS app | No | No | No | Its WebKit, or the real window with the DEBUG channel | Yes | Any recorder decides |
| Input is trusted | Yes | Yes | Yes | Yes for clicks and keys; hover unverified | Yes | No |
| Leaves the pointer alone | Yes | Yes | Yes | Yes | No | Yes |
| Permissions | None | None | None | Screen Recording | Screen Recording and Accessibility | Depends on the recorder |
| Speed shown is real | Roughly; timing drifts | No | Yes, if the camera is light | Yes, if the camera is light | Yes | Yes |
| Frame timing | Variable, encoder-limited | Deterministic within a frame | Stamped, then exact in the composite | Stamped by the window server, then exact | Stamped | Recorder’s |
| Cursor and overlays | In-page, at record time | Composited | Composited, restylable | Composited, restylable | Real cursor; polish needs post | In-page |
| Menus and popovers | No | No | No | With the application filter | Yes | No |
| Runs unattended | Yes | Yes | Yes | Once permission is granted | No | Yes |
| New third-party dependencies | Playwright | None | None | None | None | None |
| Product changes | None | None | None | A host target; later a DEBUG channel | None | A shipped feature |

## Options Considered

### Option A: A Recorder and a Person

**Description:** Record by hand with Screen Studio, Cap, or OBS.

**Pros:**

- The best-looking result today with no engineering.

**Cons:**

- Not regenerable, which is the requirement.
- Every UI change means another session.

### Option B: A Playwright-Based Demo Tool

**Description:** Adopt Argo or Playwright’s own Screencast API.

**Pros:**

- Works now for the web interface, with overlays and chapters.

**Cons:**

- Adds an automation library this repository deliberately avoids.
- Real-time capture with an encoder that cannot be configured, and overlays baked into
  the take.
- Web only.

### Option C: Chrome Over Raw CDP, Record Real and Composite Later

**Description:** Drive Metabrowser in headless Chrome with the repository’s CDP session,
capture frames and an event track, and composite on a stage.

**Pros:**

- No new dependencies and no permissions.
  Runs in CI.
- Reuses the transitions recorder’s input and region code.

**Cons:**

- Not the native app.
- CDP capture cost on real pages is unmeasured.

### Option D: Chrome With Deterministic Stepping

**Description:** Step virtual time and screenshot each frame.

**Pros:**

- Repeatable frames, and the camera cannot slow the app.

**Cons:**

- The speed shown is not real, and loads look instant.
- Stock Chrome on macOS has no `beginFrame`, and virtual time gave one hang in a short
  probe.

### Option E: Native With In-Process Input and ScreenCaptureKit

**Description:** A host or DEBUG channel injects `NSEvent`s; a window camera films
without the cursor; the same stage composites.

**Pros:**

- The app’s own engine and, with the channel, its real window.
- No Accessibility grant and no hijacked pointer.
- Frames stamped on the driver’s clock.

**Cons:**

- Hover, typing, camera cost, and permission prompts are unverified.
- Needs the window on screen for the take.
- Swift code to own: a camera and a host.

### Option F: Native With OS-Level Input and the Real Cursor

**Description:** Post `CGEvent`s or run XCUITest, and capture with the cursor.

**Pros:**

- Films exactly what a user’s machine does, menus included, with no app changes.

**Cons:**

- Takes over the mouse and keyboard and needs two permissions.
- The cursor’s motion is whatever was posted, and polish still needs a compositor.

### Option G: An In-Page Tour Mode

**Description:** The shell plays the script itself.

**Pros:**

- Identical in both engines; could become onboarding.

**Cons:**

- Untrusted events, no hover, no native chrome, and a shipped feature with its own
  obligations.

### Option H: A Video Framework as the Compositor

**Description:** Use Remotion or HyperFrames in place of a small stage.

**Pros:**

- Titles and transitions come with it.

**Cons:**

- A large dependency tree for a page of stage code; Remotion’s license.

### Eliminated Options

- **Playwright `recordVideo` and Cypress video:** fixed low-quality encodes for test
  evidence.
- **`screencapture -v` and AVFoundation screen input:** a display or rectangle, no
  window following, no timestamps.
- **safaridriver and remote Web Inspector:** neither drives a `WKWebView` inside an app.
- **Appium mac2 and XCUITest as the primary driver:** OS-level input with low default
  frame rates and uneven web content access.
- **Hammerspoon, Keyboard Maestro, and AppleScript as drivers:** the same class as
  Option F, with more to install.
- **Per-frame `takeSnapshot` or Core Animation rendering as the camera:** no title bar,
  no display clock, and work on the app’s main thread.
- **`beginFrame` capture:** not available in stock Chrome on macOS.
- **Interactive demo builders:** a hosted snapshot, not a video of the product.
- **Options A, G, and H**, for the reasons above.

### Short List

1. **Record real, composite later, as one toolkit with a Chrome backend (C) and a native
   backend (E).** Recommended.
2. **Chrome with deterministic stepping (D)**, kept as the fallback where a real-time
   camera proves too heavy and the video makes no speed claim.
3. **OS-level input with the real cursor (F)**, kept for single shots of native chrome
   that the in-process route cannot reach.

## Recommendations

1. **Adopt short-list option 1.** It is the only option that meets all four requirements
   at once: regenerable, real speed, the native app, and polish that can be changed
   without a new take. It is also cli-animate’s own design carried over, so the toolkit
   has one idea, not two.
2. **Build the Chrome backend first and the native backend beside it in the spike.**
   Chrome is the cheapest way to prove the scenario, track, stage, and verify, and all
   of those are shared.
   The native backend carries the unknowns, so it should be tested before anything is
   designed around it.
3. **Make the cursor synthetic on both backends.** It is what the polished recorders do,
   and it follows from choosing input that does not move the real one.
4. **Film the app’s WebKit through a host target first.** Add the DEBUG-only channel
   when a scenario needs the real window’s chrome, and not before.
5. **Ship no tour mode and no automation in release builds.**
6. **Write the helper as an injected script.** Add product attributes only where a
   target or readiness signal is missing.
7. **Never commit videos.** Scenarios and target maps are the source; videos are release
   assets, as fdu treats them.

What would change this:

- **The camera slows the app, or drops frames in transitions.** Then speed-claim videos
  come from a take with a lighter camera, and if none is light enough, from Chrome with
  the ratio stated.
- **In-process hover or typing cannot be made to work in a visible key window.** Then
  the native backend falls back to option F on a spare user session, or the first videos
  are Chrome.
- **Screen Recording prompts make unattended regeneration impractical.** Then Chrome is
  the regenerated video and native is a release-time cut.
- **CDP capture is as light as ScreenCaptureKit and the WebKit video looks no
  different.** Then the native backend can wait for the deep walkthrough’s native-chrome
  shots.

## Code Sharing with fdu’s cli-animate

The facts that bear on the choice:

- cli-animate has six runtime dependencies: `yaml`, `zod`, `commander`, `picocolors`,
  `@xterm/xterm`, and `playwright-core`.
- Metabrowser’s lockfile already holds `yaml` 2.9.0, `zod` 4.6.6, and `picocolors` 1.1.1
  at cli-animate’s versions, and `commander` one major version lower, all through the
  first-party `tryscript`. It holds no Playwright.
- Metabrowser drives Chrome over raw CDP by policy; cli-animate uses seven Playwright
  calls.
- Both repositories commit a lockfile and keep a 14-day cool-off.
  Metabrowser exempts first-party packages from the delay, with a reviewed row per
  release in
  [SUPPLY-CHAIN-SECURITY.md](../../../SUPPLY-CHAIN-SECURITY.md#audited-first-party-exceptions).
- cli-animate’s plan left extraction as an open question and said the package depends on
  nothing in fdu.
- fdu built a spike first and then rebuilt it as the package; the spike’s code was not
  kept.

### (a) Extract a Common Library Now

**Pros:**

- One copy from the start.
  cli-animate was laid out for it.

**Cons:**

- The seams between core and backends are not known until a second backend exists.
  Extracting first means refactoring a working, verified terminal pipeline around
  guesses.

### (b) Borrow the Code Into Metabrowser and Consolidate Later

**Pros:**

- Fastest start; no change to fdu.

**Cons:**

- Two copies that drift.
  “Later” tends not to come, and Metabrowser would end up owning a second toolkit.

### (c) Vendor fdu Under `vendor/fdu`

**Pros:**

- Exact reuse without publishing anything.

**Cons:**

- Brings a Rust repository into this one to use one TypeScript package.
- Still installs Playwright and xterm.js, through a second lockfile or this one.
- Biome skips `vendor/`, but the public-hygiene and distribution checks would need
  exclusions, and updates are manual.

### Recommendation

**Choose (a), sequenced after the spike.** The destination is one toolkit repository
that fdu and Metabrowser both consume.
The spike borrows a few files under (b) for its own lifetime only, with a rule that
nothing borrowed outlives it.
(c) is rejected.

The reasoning: the criterion is clean end-to-end code, and that means one copy of the
core.
But the right time to cut the core out is when the GUI backends have shown where it
ends, which is what fdu’s own spike-then-package history did for the terminal.

The consolidation path:

1. **Spike in Metabrowser.** Copy `profiles.ts`, the frame arithmetic from `verify.ts`,
   and `typing.ts` into the spike, each with a header naming the fdu path and commit,
   unmodified where possible.
2. **Extract unchanged.** Move `packages/cli-animate` to its own repository as it is,
   with its tests, docs, and skill.
   fdu consumes it by exact version and keeps `examples/fdu/`. No behaviour changes in
   this step, so its end-to-end test is the proof.
3. **Split core from the terminal backend** inside the new repository, along the seams
   the spike found.
4. **Replace playwright-core with a raw CDP module.** This satisfies Metabrowser’s rule
   and removes fdu’s largest dependency.
   The stage needs only launch, a page with a viewport and scale, navigate, evaluate,
   resize, and screenshot.
5. **Add the web and macOS backends.** xterm.js stays a dependency of the terminal
   backend only, so Metabrowser never installs it.
   The window camera is Swift on system frameworks, built from source.
6. **Metabrowser adopts it** as an exactly pinned first-party development tool, with a
   row in the first-party table.
   It is invoked by a Make target that regenerates a video and is not part of
   `make verify`. Metabrowser keeps scenarios, the target map, corpus setup, and the
   host.

The toolkit needs a new name, since it will no longer animate only command lines.

## Spike Plan

The spike proves the concepts end to end and tries the serious alternatives side by
side. It must produce a real video.

### Where It Lives

`explorations/gui-demo/`, modelled on fdu’s `explorations/terminal-demos/` (a README,
scenarios, a recorder, a renderer, a stage page, a timing check, and a comparisons
folder). This repository’s [explorations](../../../explorations/README.md) already hold
one-time spikes beside its measurement loops, as
[plugin-worker-spike](../../../explorations/plugin-worker-spike/README.md) is.
It is not part of the build, the gate, or any release.

```text
explorations/gui-demo/
  README.md                  what it is, how to run it, the results table, provenance of borrowed files
  .gitignore                 out/
  scenarios/
    quick.yaml               the 30 s click-through, for both backends
    targets.yaml             names to selectors, and the readiness map
  lib/
    scenario.mjs             load and validate
    track.mjs                the take format: frames and events on one clock
    pointer.mjs              seeded pointer path and duration
    typing.mjs               borrowed from cli-animate
    profiles.mjs             borrowed from cli-animate
    frames.mjs               frame placement, borrowed from cli-animate's verify
    helper.js                the injected page helper: targets, waits, per-frame state
  backends/
    chrome/driver.mjs        raw CDP on tests/dom/chrome-session.mjs
    chrome/camera-screencast.mjs
    chrome/camera-virtual-time.mjs
    macos/camera/            a SwiftPM package: the ScreenCaptureKit window camera
    macos/driver.mjs         speaks to the host over stdio
  stage/stage.html           the compositor, with the seek contract
  take.mjs                   scenario to take
  render.mjs                 take to master to deliveries
  verify.mjs                 the checks
  comparisons/               side-by-side outputs' notes
```

It is JavaScript with JSDoc on Node 24, like `tests/dom/`, with no new dependencies:
`yaml` and `zod` are in the root lockfile already.
Biome lints `explorations/**`, so it is held to the repository’s standard.

One file sits outside the directory.
SwiftPM requires a target’s sources inside its package, so the native host is a `drive`
mode added to
[WebKitDriver.swift](../../../apps/macos/webkit-gate/driver/WebKitDriver.swift), which
no product ships.
Takes, masters, and videos go to the gitignored `out/`, since rerunning
recreates them; anything the README’s results cite is committed beside it, as
[Durable Storage](../../../explorations/performance-loop/README.md#durable-storage)
requires.

### Experiments in Order

The accept thresholds below are proposals.
Each is confirmed or replaced once the first pairs show the run-to-run spread.

| # | Experiment | Proves or measures | Pass | Output |
| --- | --- | --- | --- | --- |
| 1 | Chrome driver, helper, and track, with no camera | Named targets resolve; waits resolve on readiness signals with no sleeps; input is trusted | Five runs in a row complete with the same steps and target rectangles | `track.jsonl` and a receipt of per-step latency |
| 2 | Chrome cameras side by side: screencast, and virtual-time stepping | Delivered frame rate and gap spread through the navigation pane’s slide and Quick Search opening; step latency with the camera on and off in back-to-back pairs; frame hashes across three stepped runs | At most one missed frame in any half second of a transition, and a latency ratio within 1.1 | A table, and two takes |
| 3 | The stage | Cursor path, click ripple, key badge, one caption, one zoom, composited frame by frame; borrowed profiles; the frame-exact check on the composite | `verify` passes on the lossless master | `out/quick-chrome.mp4`, the first real video, 20 to 40 s, and a GIF |
| 4 | The window camera alone, on the development app opened with `make run` | Display-time gaps, idle frames, Retina size, title bar and shadow; single-window against application filter with the folder chooser open; ProRes 4444 against lossless x264 and what each costs the app; what permission prompts appear | 60 complete frames a second through transitions, a latency ratio within 1.1, and a second run with no prompt | A table and a raw take |
| 5 | In-process input in the host’s visible window | Hover applies, text inserts, `T` opens Quick Search, events are trusted, and the system cursor does not move | The quick scenario completes with no Accessibility prompt | `out/quick-webkit.mp4` |
| 6 | The real cursor, same scenario, `CGEvent` input with the cursor captured | Side by side with experiment 5: smoothness, polish, setup, and what it takes over | A written comparison; it is a judgement | `out/quick-realcursor.mp4` |
| 7 | The real window, gated on experiment 5 | A DEBUG channel prototyped as a patch on the spike branch, filming the app’s own title bar and folder chooser | The menu appears in the application-filter capture | `out/quick-app.mp4` |

Experiments 5 and 6 answer the synthetic-or-real cursor question with two videos of the
same script. Experiments 2 and 4 answer the camera question for each backend, and a
headed Chrome filmed by the window camera can be added to experiment 4 for a direct
comparison. Experiment 6 takes over the mouse for the length of the take and should run
only when the user starts it.
Experiment 7 is the one that edits app sources, and its patch is not merged with the
spike.

### What Graduates

- **Into the toolkit:** the scenario schema and target-map format, the take format, the
  pointer model, the stage, the checks, the CDP driver and cameras, the window camera,
  and the host protocol.
- **Stays in Metabrowser:** scenarios, `targets.yaml`, corpus setup, the host mode, a
  Make target, and a short guide.
- **Thrown away:** `take.mjs`, `render.mjs`, and `verify.mjs` as scripts.
  They are rebuilt as CLI commands, as fdu rebuilt its spike.

## Next Steps

Proof of concept:

- [ ] First probe: in-process `NSEvent` hover and typing in a visible key window
  (experiment 5’s first hour).
  The native design rests on it.
- [ ] Second probe: ScreenCaptureKit on this machine: frame rate, display-time gaps, and
  what prompts macOS 26 shows.
- [ ] Third probe: step latency with each camera on and off, in back-to-back pairs.
- [ ] Create `explorations/gui-demo/` and run experiments 1 to 3 to the first Chrome
  video.
- [ ] Run experiments 4 and 5 to the first WebKit video.

Quick click-through:

- [ ] Build the demo corpus and offline pull-request cache; check what loads offline.
- [ ] Run experiment 6 and choose the cursor approach from the two videos.
- [ ] Record the camera and cursor decisions in the spike’s README.
- [ ] Publish the quick click-through for review, with its receipt.

Deep walkthrough:

- [ ] Captions with automatic placement, chapters, zoom, and hold trimming in the stage.
- [ ] Decide on the DEBUG channel from experiment 7, and add it only if the walkthrough
  needs the real window.
- [ ] Add any missing target or readiness attributes to the product, each with a test.
- [ ] Write the full scenario and run every check in [Verification](#8-verification).

Reuse and extraction:

- [ ] Extract cli-animate to its own repository unchanged; point fdu at it.
- [ ] Split core and terminal backend; replace playwright-core with raw CDP.
- [ ] Move the web and macOS backends in; choose the name.
- [ ] Adopt it in Metabrowser as a pinned first-party tool; delete the spike.

## Methodology

I read cli-animate at fdu’s `origin/main`: its README, plan, research brief,
`render.ts`, `profiles.ts`, `verify.ts`, `scenario.ts`, `typing.ts`, `stage.html`, the
showcase scenario, and `package.json`, and the history of its spike directory.
In this repository I read `AGENTS.md`, the supply-chain rules, the macOS app’s README
and architecture document, the WebKit driver, the Chrome session, the transitions
recorder’s header and input code, the keyboard guide, and the parts of the shell that
the scenarios name. Every selector in the examples was found by search in the source.

For prior art I ran web searches and read the pages cited below.
Where I saw only a search summary, the text says so: Screen Studio’s cursor handling,
the `CGEvent` permission, the XCUITest reports, and four of the Playwright-based tools.
I did not read documentation for Kap, FocuSee, Tella, Keyboard Maestro, or AppleScript,
and found nothing on how Raycast, Linear, Zed, or Warp make their videos.

Three probes ran, each under a minute, from files outside the repository:

1. A Swift file using ScreenCaptureKit, `NSEvent` synthesis, and `takeSnapshot`,
   type-checked against the macOS 26 SDK. It ran nothing.
2. A Node script on this repository’s Chrome session, against headless Chrome 152 and an
   inline test page: trusted input, screenshot cost, screencast cadence, virtual-time
   stepping, and `beginFrame`. An earlier version hung and was stopped; the bounded
   rerun is the one reported.
3. A Swift program that loads a test page in a `WKWebView` inside a window never ordered
   on screen, from a process that never activates, and hands it `NSEvent`s.

Limits: no ScreenCaptureKit capture ran; no probe touched Metabrowser’s own pages or
app; the snapshot timing from probe 3 is for a hidden trivial page and is not reported
as a result; every probe figure is one run on one machine.

## References

First-party:

- [cli-animate README](https://github.com/jlevy/fdu/blob/main/packages/cli-animate/README.md),
  [plan](https://github.com/jlevy/fdu/blob/main/packages/cli-animate/docs/project/specs/active/plan-2026-10-04-cli-animate.md),
  and
  [research brief](https://github.com/jlevy/fdu/blob/main/packages/cli-animate/docs/project/research/research-2026-10-04-terminal-demo-recordings.md)
  (project documents with measurements)
- [Native macOS App Architecture](../architecture/arch-macos-app.md),
  [the app’s README](../../../apps/macos/README.md),
  [Parity Registry](../architecture/arch-parity-registry.md), and
  [the macOS app packaging brief](research-2026-11-08-macos-app-packaging.md)

Official documentation:

- [Playwright Screencast class](https://playwright.dev/docs/api/class-screencast) and
  [Playwright videos](https://playwright.dev/docs/videos)
- [Puppeteer `Page.screencast`](https://pptr.dev/api/puppeteer.page.screencast)
- [Cypress screenshots and videos](https://docs.cypress.io/app/guides/screenshots-and-videos)
- Chrome DevTools Protocol, `HeadlessExperimental` and `Emulation`, read through
  [a mirror of the protocol reference](https://cdpstatus.reactnative.dev/devtools-protocol/tot/HeadlessExperimental)
- Apple,
  [Meet ScreenCaptureKit](https://developer.apple.com/videos/play/wwdc2022/10156/) and
  [Take ScreenCaptureKit to the next level](https://developer.apple.com/videos/play/wwdc2022/10155/)
  (WWDC22)
- Apple,
  [SCStreamConfiguration](https://developer.apple.com/documentation/screencapturekit/scstreamconfiguration),
  and `SCStream.h` in the macOS 26 SDK, read locally
- Apple,
  [WKWebView `takeSnapshot`](https://developer.apple.com/documentation/webkit/wkwebview/takesnapshot(with:completionhandler:))
- Apple,
  [Fix failures faster with Xcode test reports](https://developer.apple.com/videos/play/wwdc2023/10175/)
  (WWDC23)
- `screencapture(1)` and `xcrun simctl io` help, read locally
- WebKit,
  [Enabling the Inspection of Web Content in Apps](https://webkit.org/blog/13936/enabling-the-inspection-of-web-content-in-apps/)
- Tauri, [WebDriver testing](https://v2.tauri.app/develop/tests/webdriver/)
- Appium,
  [mac2 driver execute methods](https://appium.github.io/appium-mac2-driver/latest/reference/execute-methods/)
- Hammerspoon, [hs.eventtap](https://www.hammerspoon.org/docs/hs.eventtap.html)
- obs-websocket,
  [protocol](https://github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md)
  (first part read)

Vendor engineering write-ups and marketing:

- HeyGen, [HTML to video](https://www.heygen.com/research/html-to-video) (engineering
  write-up)
- PostHog,
  [Multimodal models need video. We froze time to give it to them](https://posthog.com/blog/multimodal-models-need-video)
  (engineering write-up)
- Screen Studio, [Auto zoom](https://screen.studio/guide/auto-zoom) (vendor guide)
- Supademo,
  [Storylane vs Arcade vs Supademo](https://supademo.com/blog/storylane-vs-arcade-vs-supademo)
  (vendor comparison, self-interested)

Community and independent:

- [Playwright issue 31424](https://github.com/microsoft/playwright/issues/31424), on the
  fixed video encoder (issue thread)
- [Replacing Playwright’s hardcoded VP8 encoder](https://dev.to/mutsuntsai/replacing-playwrights-hardcoded-vp8-encoder-a-deep-dive-into-pagescreencast-43ee)
  (independent measurements by one developer)
- [puppeteer-capture README](https://cdn.jsdelivr.net/npm/puppeteer-capture@1.58.0/README.md)
  (project documentation)
- [Argo](https://github.com/shreyaskarnik/argo) (project README)
- [Screenize README](https://raw.githubusercontent.com/syi0808/screenize/main/README.md)
  and [Cap](https://github.com/CapSoftware/Cap) (project READMEs)
- [Record a product demo with Playwright](https://flaviocopes.com/record-demo-video-playwright/)
  (tutorial)
- [Presenting with VS Code Screencast Mode](https://dev.to/chris_ayers/presenting-with-vs-code-screencast-mode-1oa3)
  (community article)
- 9to5Mac,
  [macOS Sequoia screen recording prompts move to monthly](https://9to5mac.com/2024/08/14/macos-sequoia-screen-recording-prompt-monthly/)
  (press, 2024)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
