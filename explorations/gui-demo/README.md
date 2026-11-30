# GUI Demo Videos: Spike

**Status:** Chrome experiments 1 to 3 and native experiment 5 done, with a video from
each backend. Experiment 4 waits on a Screen Recording grant; 6 is dropped; 7 is next.
A one-time spike, not a measurement loop.

This spike tests the design in
[Scripted Demo Videos of the Metabrowser GUI](../../docs/project/research/research-2026-11-29-gui-demo-videos.md).
A YAML scenario drives the real app with trusted input in real time.
A camera films the app without a cursor, and an event track records every input, pointer
sample, and target on one clock.
A frame-stepped HTML stage then draws the cursor, click ripples, key badges, captions,
and zoom over the captured frames.
The stage renders a lossless master, and a web MP4 and a GIF are derived from it.
`verify` checks the master frame by frame and the take step by step.

One scenario runs on either backend: headless Chrome, or the app’s own web view class in
a native window (`--backend macos`), driven by the same driver code.
It is the toolkit’s two backends and shared core, built to find where the core ends
before any of it is extracted
([Code Sharing](../../docs/project/research/research-2026-11-29-gui-demo-videos.md#code-sharing-with-fdus-cli-animate)).
Nothing here is part of the build, the gate, or a release.

## Run It

You need:

- Node 24
- Google Chrome
- ffmpeg with libx264
- this checkout’s `.venv/bin/metab` (`make install`)
- a signed-in `gh`
- for the native backend, Xcode’s Swift toolchain, to build the host (`apps/macos`)

One command runs the whole pipeline and leaves `attic/gui-demo/quick-chrome.mp4`:

```shell
node explorations/gui-demo/make.mjs
```

`--backend macos` films the same scenario in the native host and leaves
`attic/gui-demo/quick-webkit.mp4`. The host shows a window at the top left of the screen
for the take’s length, never takes focus, and needs no permission.

```shell
node explorations/gui-demo/make.mjs --backend macos
```

Each step can also run alone:

| Command | Does |
| --- | --- |
| `node explorations/gui-demo/setup.mjs` | Clone the corpus, then run the scenario once against GitHub to fill the demo cache every take starts from |
| `node explorations/gui-demo/take.mjs --camera jpeg --github live` | Film a take: `track.jsonl`, `frames/`, and `receipt.json` |
| `node explorations/gui-demo/take.mjs --backend macos --camera snapshot --out attic/gui-demo/takes/native` | Film the same take in the native host |
| `node explorations/gui-demo/render.mjs` | Compose the take on the stage; write the master, the web MP4, and the GIF |
| `node explorations/gui-demo/verify.mjs` | Run every check; exit nonzero on a failure |
| `node explorations/gui-demo/exp1.mjs` | Experiment 1: five takes with no camera |
| `node explorations/gui-demo/exp2.mjs` | Experiment 2: the two Chrome cameras side by side |
| `node explorations/gui-demo/exp5.mjs` | Experiment 5: the native backend, its input, and its camera |

Generated files go to `attic/gui-demo/` at the repository root.
Git ignores that directory, and Biome and codespell skip it.
The demo home lives outside the checkout, in the user’s cache directory (`DEMO_HOME` in
`corpus.mjs`), and holds the corpus, a clone of this repository at `CORPUS_TAG`, and the
server’s cache, configuration, and state.
Rerunning `setup.mjs` recreates all of it.
Takes never touch the developer’s own cache, configuration, or recent targets.

## Layout

| Path | Holds |
| --- | --- |
| `scenarios/quick.yaml` | The quick click-through: Files, Quick Search, pull request #974 and its Changes, Home |
| `scenarios/transitions.yaml` | The two transitions experiment 2 films |
| `scenarios/targets.yaml` | Metabrowser’s target map: names to selectors, readiness waits, busy states |
| `core/` | The shared core: scenario loading, the track, the pointer and typing models, the injected page helper, the stage’s state, frame arithmetic, encoding profiles |
| `backends/chrome/` | The web backend: Chrome over raw CDP, the driver both backends use, and Chrome’s two cameras |
| `backends/macos/` | The native backend: the host that runs the app’s web view (`apps/macos/webkit-gate/driver/Drive.swift`), and its snapshot camera |
| `stage/` | The compositor page, with cli-animate’s seek contract |
| `corpus.mjs` | The application half: the corpus, the demo home, and the server |
| `take.mjs`, `render.mjs`, `verify.mjs`, `setup.mjs`, `make.mjs` | The pipeline |
| `exp1.mjs`, `exp2.mjs`, `results/` | The experiments and their committed results |

## Results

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
| 4 | ScreenCaptureKit window camera | 60 complete frames a second through transitions, latency ratio within 1.1, no prompt on a second run | Not run: it needs a Screen Recording grant | Waiting |
| 5a | Native input: the quick scenario in the app’s web view, no permission granted | The quick scenario completes with no Accessibility prompt; events trusted | 6 of 6 takes completed; 0 untrusted of 623 events seen; identical steps and target rectangles; no prompt; the host never took focus, and kept 1,081 real events from a person’s pointer out of the takes ([exp5.json](results/exp5.json)) | Pass |
| 5b | Does the snapshot camera slow the app? | Median step-latency ratio at most 1.1 over 3 alternating pairs | 1.91: typing went from 30 ms to 500 to 590 ms | Fail |
| 5c | Snapshot camera cadence through the 180 ms slide | At most 1 missed frame at 60 fps | 1 to 2 frames in the slide, 10 to 11 missed, largest gap 86 to 145 ms | Fail |
| 5d | The WebKit video | `verify` passes on the lossless master | All 8 checks pass on the 29 s quick video from `make.mjs --backend macos` (513 of 513 expected changes, none unexpected) | Pass |
| 6 | The real cursor with `CGEvent` | (a judgement) | Dropped: it needs an Accessibility grant and takes over the person’s pointer | Dropped |

Step latencies in the quick scenario, input to ready, median of five runs: clicks 30 to
116 ms, keys 26 to 122 ms, typing 17 to 138 ms, and opening pull request #974 from the
warm demo cache 734 ms.

## What Changes the Brief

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
- **`takeSnapshot` is a still camera, not a motion camera.** Each snapshot is drawn by
  the page’s own web process, which nearly doubled step latency, and only one or two
  land inside a 180 ms slide.
  Native motion needs ScreenCaptureKit, which reads what the window server composited
  and costs the page nothing (experiment 4).

## Borrowed Files

These are ported from fdu’s `packages/cli-animate` at commit `9d6dba3c`, changed only as
far as a port from TypeScript to JavaScript with JSDoc needs, so consolidation is a
diff. Each names its source in its header.
Nothing borrowed outlives the spike.

| File here | fdu source |
| --- | --- |
| `core/profiles.mjs` | `src/profiles.ts` |
| `core/typing.mjs` | `src/typing.ts` |
| `core/frames.mjs` | The frame arithmetic of `src/verify.ts` |
| `render.mjs` (`capture`, `probe`, `deliver`) | `src/render.ts`, with this repository’s CDP session in place of playwright-core |
| `stage/stage.js` (the seek contract) | `stage/stage.html` |

`core/scenario.mjs` follows `src/scenario.ts`’s conventions without borrowing its code.
`core/pointer.mjs` is new, as the typing model’s sibling.

## Next

- Experiment 4: a ScreenCaptureKit window camera in the host, the native backend’s
  motion camera. It needs a Screen Recording grant for the app that starts the take.
- Experiment 7: the same drive protocol behind a DEBUG channel in the real app, to film
  its own title bar, menus, and folder chooser.
- The deep walkthrough scenario, as the brief’s
  [Spike Plan](../../docs/project/research/research-2026-11-29-gui-demo-videos.md#spike-plan)
  orders it.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
