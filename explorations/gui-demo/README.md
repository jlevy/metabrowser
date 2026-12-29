# GUI Demo Videos

**Status:** Metabrowser’s adapter for [vidtk](https://github.com/jlevy/vidtk), the demo
video toolkit extracted from this exploration’s spike.
The scenarios check offline in CI (`make demo-check`). The pinned vidtk films every
demo, in headless Chrome or in the native macOS window.

vidtk films a scenario, renders it, and verifies every frame.
This folder holds what is Metabrowser’s own: the scenarios, the target map that turns
their names into selectors, the corpus and demo home a take serves, and the list of
demos the repository makes.
The demos use the pinned [vidtk](https://github.com/jlevy/vidtk) submodule at
`vendor/vidtk`. See the [development guide](../../docs/dev-workflow.md#demo-videos) for
setup and [UI smoothness checks](../../docs/dev-workflow.md#checking-ui-smoothness).

## Run It

You need what `node explorations/gui-demo/demo.mjs --vidtk doctor` names (Node, Google
Chrome, and ffmpeg; for the macOS backend, macOS 14.4 or later and Xcode’s Swift
toolchain), and this checkout’s `.venv/bin/metab` from `make install`. Demos that open
Pulls also need a signed-in `gh` to fill their cache.

```shell
make demo-check
make demo DEMO=quick-macos-frame
make demo DEMO=quick-chrome DEMO_FLAGS=--setup DEMO_ARGS='--set pointer.seed=9'
```

`make demo-check` dry-runs every demo through vidtk: each scenario, its target map, and
its settings load, and vidtk’s checks find no problem.
It also holds the README’s demo block to the set `docs/demos/metabrowser-demo.json`
declares (`vidtk check`). It starts no server, browser, or host.

`make demo DEMO=NAME` makes one demo.
It clones the corpus, serves it with `metab`, and runs `vidtk make` into
`attic/gui-demo/NAME/`. `DEMO_ARGS` go to `vidtk make`, so `--set` changes any setting
for one run. Demos that open Pulls fill a shared cache at setup.
`DEMO_FLAGS=--setup` rebuilds that cache for a Pulls demo or rehearses a local demo
without filming. For the quick scenario, setup also fills the file lists beside the
selected pull request.
Before capture, a headless rehearsal opens the Pulls landing after the UI groups its
stacks. The filming server prepares the guide and diff views from that trace.
With live GitHub access, it also fetches headers for the neighboring rows that come into
view and refreshes the pull requests the rehearsal opened.
Demos that open Pulls read GitHub through the developer’s signed-in `gh`. Use
`DEMO_FLAGS='--github cache'` to serve pull requests from the kept cache.
Local demos use cache mode by default and can start with an empty cache.

`make demo-prepare DEMO=NAME DEMO_ARGS='--repo jlevy/metabrowser --tag demos'` readies a
made demo for publishing, as the
[development guide](../../docs/dev-workflow.md#publishing-a-demo-from-a-release) says.
`demo.mjs`’s `DEMOS` names each demo, its scenario, and the settings and deliveries it
adds:

| Demo | Scenario | Made |
| --- | --- | --- |
| `quick-macos-frame` | [quick.vidtk.md](scenarios/quick.vidtk.md) as written | The hero README demo: studio-framed native window with floating keystroke pills, captions, WebP, and still |
| `files-macos-frame` | [files-explore.vidtk.md](scenarios/files-explore.vidtk.md) as written | Files/Bytes overview, full Treemap (`M`), age grouping, JSON `Values`/`Tree`, and distraction-free Mermaid doc (`\`) |
| `pulse-macos-frame` | [pulse-history.vidtk.md](scenarios/pulse-history.vidtk.md) as written | Repository Pulse (`L`), Activity (`Y`), Contributors (`C`), and Commits graph & diff (`H`) |
| `pulls-macos-frame` | [pr-review.vidtk.md](scenarios/pr-review.vidtk.md) as written | Pulls (`P`), `#` Quick Search, multi-step Guided Review (`R`), Docs diff (`D`), and Split/Unified Changes (`G`, `L`) |
| `quick-chrome` | quick.vidtk.md on Chrome | The hero demo in headless Chrome |
| `transitions-chrome` | [transitions.vidtk.md](scenarios/transitions.vidtk.md) as written | The camera comparison on Chrome’s screencast |
| `transitions-macos` | transitions.vidtk.md on macOS | The camera comparison on the macOS window camera |
| `home-macos-frame` | [home.vidtk.md](scenarios/home.vidtk.md) as written | The home screenshot, a still |
| `walkthrough-chrome` | [walkthrough.vidtk.md](scenarios/walkthrough.vidtk.md) as written | The longer walk through |

Before publishing a walkthrough capture, compare the tab names, controls, and visible
states with the [UI Walkthrough](../../docs/guide-ui-walkthrough.md).
When a UI change affects a step, update the prose and the scenario together.
Replace a walkthrough still when its view no longer matches the capture.

## Scenarios

A scenario uses vidtk’s `.vidtk.md` envelope: a Markdown file whose YAML front matter
begins with `format: vidtk/v1.0` and holds the script, and whose body documents the
scenario for people who edit it.
The top-level keys are `format`, vidtk’s settings (`window`, `video`, `stage`,
`pointer`, `typing`, `captions`, `hygiene`, holds), and the scenario’s own fields
(`title`, `url`, `targets`, `steps`). `vidtk schema` prints the JSON Schema and
`vidtk settings FILE` each value with its source.
The model is strict, so an unknown key is an error that names it.

Two things are particular to this repository:

- `url` is `$METABROWSER_DEMO_URL`, which `demo.mjs` sets to the server it starts.
  A dry run sets it to an address it never opens.
- [targets.yaml](scenarios/targets.yaml) is Metabrowser’s target map.
  A UI change that breaks a selector is fixed there, in one place, and a name the map
  lacks fails `make demo-check`.

gui-demo’s scenarios were SoftSchema records with the script under a `scenario:` key;
vidtk’s envelope puts it at the top level, with the window, seeds, and hygiene rules as
settings and the frame under `video.camera.frame`.

## Review a Take

A take walks a person’s path through the real product, so whatever makes that path look
slow or unfinished shows up in it.
A video is done only when vidtk’s `verify` passes every check and the frames look clean.
Read `loading` first: every busy state the film shows is a defect in the app, not in the
film, so fix it in the app rather than hiding it with a longer hold.
Trace each to a read the page made late (the client) or a read that was slow to answer
(the server).
`node explorations/gui-demo/demo.mjs --vidtk audit attic/gui-demo/NAME/*.take` lists,
step by step, the busy states the page showed and the reads it made again.
For the server, `profile_metab.py` runs `metab` under cProfile:

```shell
uv --config-file uv.toml run --frozen python explorations/gui-demo/profile_metab.py \
  OUT.prof DIR --no-open --port PORT
```

Point `GUI_DEMO_METAB` at another worktree’s `.venv/bin/metab` to film a fix before it
merges, and never edit the worktree a running take serves.
If cold imports or the first inventory on an external disk exceed 60 seconds, set
`METABROWSER_GUI_DEMO_STARTUP_TIMEOUT=300` to give the server five minutes to start.

## Layout

| Path | Holds |
| --- | --- |
| `scenarios/` | The scenarios and the target map |
| `demo.mjs` | The demos, the offline check, the run around `vidtk make`, and `demo-prepare` |
| `corpus.mjs` | The corpus (this repository at HEAD), the demo home in the user’s cache directory, its kept cache, and the `metab` server |
| `profile_metab.py` | `metab` under cProfile, for tracing a slow first request |
| `results/` | The spike’s experiment results, the research record below |

Output goes to `attic/gui-demo/`, which Git ignores.
The demo home is outside the checkout (`DEMO_HOME` in `corpus.mjs`), and
`METABROWSER_GUI_DEMO_HOME` moves it.

## Research Record

This folder held gui-demo, the spike that became vidtk: a toolkit with a Chrome and a
native macOS backend, built in [#987](https://github.com/jlevy/metabrowser/pull/987) and
[#989](https://github.com/jlevy/metabrowser/pull/989) to answer
[Scripted Demo Videos of the Metabrowser GUI](../../docs/project/research/research-2026-11-29-gui-demo-videos.md),
and moved to vidtk by
[the shared toolkit plan](../../docs/project/specs/active/plan-2026-12-01-shared-demo-toolkit.md).
Its code, the experiments’ scripts among it, is in this folder’s history
(`git log -- explorations/gui-demo/core`); the files the findings below name were its
files, and vidtk now holds that code.
Its results and findings stay here, because they set vidtk’s design.

### Results

Measured on a 10-core Mac with headless Chrome 152 and macOS 26.5’s WKWebView, at a load
average of 12 to 14 for the Chrome rows and 40 to 86 for the native ones.
Treat the latency and cadence figures as a rough cut: they come from a loaded machine.

| # | Experiment | Rule (from the brief) | Result | Verdict |
| --- | --- | --- | --- | --- |
| 1 | Driver, helper, and track, no camera | Five runs complete with the same steps and target rectangles | 5 of 5 completed; identical steps, target rectangles, and input sent; 0 untrusted events of 144 seen per run; 55 of 55 waits resolved ([exp1.json](results/exp1.json)) | Pass |
| 2a | Does filming slow the app? | Median step-latency ratio, screencast to no camera, at most 1.1 over 3 alternating pairs | 1.002 ([exp2.json](results/exp2.json)) | Pass |
| 2b | Screencast cadence through the navigation pane’s 180 ms slide | At most 1 missed frame at 60 fps | 37 to 42 fps delivered, 3 to 5 frames missed, largest gap 35 to 84 ms | Fail |
| 2c | Virtual-time stepping repeats itself | (no rule; measured) | 155 frames a run; 154 and 151 of 155 equal to the first run; 127 to 135 ms of wall time per frame | Not repeatable |
| 3 | Stage, master, deliveries, and checks | `verify` passes on the lossless master | All 8 checks pass on the 24 s quick video: waits, input, holds, frames (714 of 714 expected changes, none unexpected), cursor, captions, hygiene, delivery | Pass |
| 4a | Does the ScreenCaptureKit window camera slow the app? | Median step-latency ratio at most 1.1 over 3 alternating pairs | 1.00, with no permission granted and no prompt: the host films only its own window ([exp4.json](results/exp4.json)) | Pass |
| 4b | Window camera cadence through the 180 ms slide | At most 1 missed frame at 60 fps | 10 frames in each slide, 47 fps, 2 missed, largest gap 50 to 54 ms, at a load average of 39 to 53 | Fail, narrowly |
| 4c | The window camera’s videos | `verify` passes on the lossless master | All 8 checks pass on the 25 s quick video filmed with the window camera, with and without the window’s frame (`make.mjs --backend macos --frame`) | Pass |
| 5a | Native input: the quick scenario in the app’s web view, no permission granted | The quick scenario completes with no Accessibility prompt; events trusted | 6 of 6 takes completed; 0 untrusted of 623 events seen; identical steps and target rectangles; no prompt; the host never took focus, and kept 1,081 real events from a person’s pointer out of the takes ([exp5.json](results/exp5.json)) | Pass |
| 5b | Does the snapshot camera slow the app? | Median step-latency ratio at most 1.1 over 3 alternating pairs | 1.91: typing went from 30 ms to 500 to 590 ms | Fail |
| 5c | Snapshot camera cadence through the 180 ms slide | At most 1 missed frame at 60 fps | 1 to 2 frames in the slide, 10 to 11 missed, largest gap 86 to 145 ms | Fail |
| 5d | The WebKit video | `verify` passes on the lossless master | All 8 checks pass on the 29 s quick video from `make.mjs --backend macos` (513 of 513 expected changes, none unexpected) | Pass |
| 6 | The real cursor with `CGEvent` | (a judgement) | Dropped: it needs an Accessibility grant and takes over the person’s pointer | Dropped |

Step latencies in the quick scenario, input to ready, median of five runs: clicks 30 to
116 ms, keys 26 to 122 ms, typing 17 to 138 ms, and opening pull request #974 from the
warm demo cache 734 ms.

### What Changes the Brief

- **Film live GitHub from a prefilled cache.** In `cache` mode the product says on each
  pull request that it could not refresh it, which is correct offline behaviour but
  wrong for a demo. `setup.mjs` fills the demo cache once; takes then run `live` and read
  from it, so #974 opens in under a second instead of 4.3 s.
- **Pin the content.** The newest pull request changes daily.
  The scenario opens merged pull request #974 by number through `#`, not the first row
  of the list.
- **The screencast is light but misses frames in fast motion.** It costs the app nothing
  measurable, but at 2x it drops frames in a 180 ms slide.
  Scenes with motion need a better camera: ScreenCaptureKit on the native app
  (experiment 4), the screencast at 1x, or the stepping camera where the scene makes no
  speed claim.
- **Stepping in stock Chrome on macOS is not deterministic.** There is no
  `HeadlessExperimental.beginFrame`. `pauseIfNetworkFetchesPending` never expires,
  because the shell keeps `/api/events` open, so the policy is `advance`. Animations
  must run on the main thread (`--disable-threaded-animation`), and the page clock still
  drifted 20 ms in one run.
- **The frame check compares pictures, not frame numbers.** A blinking caret sends
  frames A, B, A. An output frame that steps from A straight to the second A changes
  nothing, so identical captured frames share one content id (`core/composition.mjs`).
- **A target is in play only during its step,** and the busy states a hold must not show
  are scoped to what a step shows.
  The Pulls list fetches its rows’ change counts lazily, after the list shows, so the
  list’s placeholders are left out of `busy` (`targets.yaml`).
- **The pointer rests off the tree while the keyboard works.** A resting pointer over a
  tree row shows its tooltip in every following frame (`preview.rest`).
- **The corpus lives outside the checkout.** A clone inside the tree holds a second root
  `biome.json` and stops `make lint-check`. Output goes to `attic/gui-demo/`.

### Native Findings

- **WebKit hands a page a pointer move only while the page is active,** and the page is
  active only while its window is key (`WebFrame::handleMouseEvent` passes a buttonless
  move to the scrollbars alone otherwise).
  A window is really key only while its app is active, and macOS refuses activation to
  an app started from a terminal or an agent; the deprecated
  `activate(ignoringOtherApps:)` still takes it, but steals the person’s focus and loses
  it when they click away.
  So the host’s window says it is key (`DriveWindow`) and tells WebKit after each load;
  the app is never activated and a take runs beside whatever the person is doing.
- **WKWebView has no `mouseMoved(with:)`.** Its moves come through a tracking area’s
  observer, so a move handed to the view by the public method goes nowhere.
  The host uses WebKit’s testing entry, `_simulateMouseMove:`, and checks it exists at
  start. Presses go to the view, since AppKit swallows a press in an inactive app’s
  window as the click that activates it; keys go to the window, which hands them to the
  web view.
- **WebKit coalesces moves.** The page saw 50 to 53 of the 92 moves sent per take; hover
  and cursor shape still follow the path, and the drawn cursor comes from the track.
- **A person’s real input reaches a visible window.** The host’s window drops every
  input event it did not make, and the receipt counts them (`host.dropped`).
- **A backend may answer a press before the page has dispatched it.** WebKit does, so a
  wait now counts from the press whenever the page sees it (`core/helper.js`).
- **ScreenCaptureKit films a process’s own window with no grant.**
  `SCShareableContent.currentProcess` (macOS 14.4) offers the host its own windows
  without asking for Screen Recording, so the window camera works from a terminal, CI,
  or any agent. It costs the page nothing measurable, unlike `takeSnapshot`, and delivers
  about 57 frames a second whether or not anything changed, so repeats are deleted right
  after the take (`pruneRepeatedFrames`, core/frames.mjs): 850 to 880 MB delivered per
  quick take, 295 to 344 MB kept.
- **macOS marks a filmed window.** While ScreenCaptureKit films a window, AppKit lays a
  sharing indicator (`NSWindowSharingSessionRecipientIndicator`) over its traffic
  lights. So the window frame is not filmed: the host draws its title bar in-process with
  the indicator hidden, at the start and on each title change, and the stage draws it
  above the content with a macOS window’s corners and shadow.
  The host pins the accent for its own process (`PINNED_DEFAULTS`, host.mjs), so a Mac
  set to Graphite still films coloured traffic lights.
- **Frames are compared as pictures, not files.** Two JPEGs of slightly different pixels
  can decode to the same picture, which the frame-exact check then expects to change and
  finds unchanged, so frames are hashed by their decoded pixels.
- **`takeSnapshot` is a still camera, not a motion camera.** Each snapshot is drawn by
  the page’s own web process, which nearly doubled step latency, and only one or two
  land inside a 180 ms slide.
  The window camera is the native backend’s default.

### Borrowed Files

gui-demo ported its delivery profiles, typing model, frame arithmetic, render pipeline,
and stage seek contract from fdu’s `packages/cli-animate` at commit `9d6dba3c`, so the
two could be consolidated.
vidtk is that consolidation: each borrowed file is folded back into its source there,
and none remains here.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
