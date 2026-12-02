# GUI Demo Videos

**Status:** A working toolkit with two backends, headless Chrome and the app’s own web
view in a native macOS host, and a video from each that passes `verify`. Experiments 1
to 5 are done; 6 is dropped; 7 is a follow-up.
Its pure logic is tested in `make test` (`tests/`); filming needs Chrome, ffmpeg, and
for the native backend a Mac, so videos are made on demand, not in CI.

This toolkit implements the design in
[Scripted Demo Videos of the Metabrowser GUI](../../docs/project/research/research-2026-11-29-gui-demo-videos.md).
A scenario, a Markdown file with its steps in YAML frontmatter, drives the real app with
trusted input in real time.
A camera films the app without a cursor, and an event track records every input, pointer
sample, and target on one clock.
A frame-stepped HTML stage then draws the cursor, click ripples, key badges, captions,
and zoom over the captured frames.
The stage renders a lossless master, and a web MP4 and a GIF are derived from it.
`verify` checks the master frame by frame and the take step by step.

One scenario runs on either backend: headless Chrome, or the app’s own web view class in
a native window, driven by the same driver code.
The native backend can film the web content alone or with the window’s real macOS title
bar. The two backends and the shared core are kept apart so the core can later be
extracted
([Code Sharing](../../docs/project/research/research-2026-11-29-gui-demo-videos.md#code-sharing-with-fdus-cli-animate)).

## Any Agent or Person

Everything is a plain command and a plain file: a scenario is a Markdown document, each
step of the pipeline is a Node script, and every result is a file under
`attic/gui-demo/`. Nothing depends on an agent’s own computer-use or browser tools, so
Claude, Codex, another agent, a person, or CI runs it the same way.
No permission is asked for:

- Input is the app’s own: Chrome takes trusted events over CDP, and the native host
  hands its window events in-process, so no Accessibility grant is needed and the host
  never takes focus.
- The native window camera films only the host’s own window through ScreenCaptureKit’s
  `SCShareableContent.currentProcess`, which macOS 14.4 and later allow without a Screen
  Recording grant.

## Run It

You need:

- Node 24
- Google Chrome
- ffmpeg with libx264
- this checkout’s `.venv/bin/metab` (`make install`)
- a signed-in `gh`
- for the native backend, macOS 14.4 or later and Xcode’s Swift toolchain, to build the
  host (`apps/macos`)

A scenario file says what to film and how ([the format](scenarios/README.md)), so one
command regenerates its video:

```shell
node explorations/gui-demo/make.mjs explorations/gui-demo/scenarios/quick.md
```

That sets up the demo cache if it is missing, films, renders, and verifies, and leaves
`attic/gui-demo/NAME.mp4`, NAME being the scenario’s `video.output`. To change the
video, edit the scenario and run the command again; `--check` validates an edited
scenario without filming.
Flags override the scenario’s `video:` block for one run:

```shell
node explorations/gui-demo/make.mjs explorations/gui-demo/scenarios/quick.md --check
node explorations/gui-demo/make.mjs explorations/gui-demo/scenarios/quick.md --backend macos --frame --out quick-macos-frame
```

On the native backend the host shows a window at the top left of the screen for the
take’s length, never takes focus, and keeps a person’s real input out of the take.
`--frame` draws the window’s macOS title bar around the content; `--no-frame` films the
web content alone.

Each step can also run alone:

| Command | Does |
| --- | --- |
| `node explorations/gui-demo/setup.mjs` | Clone the corpus, then run the scenario once against GitHub to fill the demo cache every take starts from |
| `node explorations/gui-demo/take.mjs [SCENARIO]` | Film a take as the scenario says: `track.jsonl`, `frames/`, and `receipt.json` |
| `node explorations/gui-demo/render.mjs` | Compose the take on the stage; write the master, the web MP4, and the GIF (with no `--take`, the default scenario’s) |
| `node explorations/gui-demo/verify.mjs` | Run every check; exit nonzero on a failure (with no `--take`, on the default scenario’s) |
| `node explorations/gui-demo/audit.mjs [SCENARIO]` | Run the scenario’s journey with no camera and report what a person would have seen wait: each step’s busy states and for how long, and each read the page made again |
| `node explorations/gui-demo/exp1.mjs` | Experiment 1: five takes with no camera |
| `node explorations/gui-demo/exp2.mjs` | Experiment 2: the two Chrome cameras side by side |
| `node explorations/gui-demo/exp4.mjs` | Experiment 4: the native backend with the ScreenCaptureKit window camera |
| `node explorations/gui-demo/exp5.mjs` | Experiment 5: the native backend, its input, and its snapshot camera |
| `node explorations/gui-demo/core/scenario-schema.mjs --write` | Regenerate the scenario and target schemas from the zod models |

Generated files go to `attic/gui-demo/` at the repository root.
Git ignores that directory, and Biome and codespell skip it.
The demo home lives outside the checkout, in the user’s cache directory (`DEMO_HOME` in
`corpus.mjs`), and holds the corpus, a clone of this repository at its HEAD, and the
server’s cache, configuration, and state.
Rerunning `setup.mjs` recreates all of it.
`GUI_DEMO_METAB` names another `metab` to serve the take, such as another worktree’s
`.venv/bin/metab`, so a branch’s server can be filmed or audited before it merges.
Takes never touch the developer’s own cache, configuration, or recent targets.

## Review a Take

A take is also a review of the app: it walks a person’s path through the real product,
so whatever makes that path look slow or unfinished shows up in it.
Making a video has three parts: film, review, and fix.
A video is done only when the review finds nothing.

1. **Film.** Run `make.mjs --setup`, which fills the cache and films right after.
   Run them back to back because the Pulls landing target is the newest open pull
   request, so a cache filled earlier can miss it.
   While a take runs, don’t push to the repository the scenario browses.

2. **Read `verify`.** Check `loading` first.
   It lists every busy state the film shows (a placeholder, a spinner, a pending count),
   with its step, how long it showed, and when.
   On the happy path, after the first load, nothing should ever show as loading:
   everything a person goes on to open should already have been read ahead.
   Treat each entry as a defect in the app, not the film.
   Don’t hide it with a longer hold or a quieter `busy` list.
   `holds` is the same rule applied only to the pauses.
   `waits` reports each step’s ready time, and a long one is the same kind of defect
   even when nothing showed as busy.
   `node explorations/gui-demo/audit.mjs --take DIR` breaks each step down further: its
   busy states, and each read the page made again.

3. **Watch the frames.** Step through the MP4 around each step.
   A check cannot judge everything: a flash, a jump, text in the wrong place, or a
   caption that says the wrong thing.

4. **Trace each defect to its cause.** Is it a read the page made late, when it could
   have read ahead (client)?
   Or a read that was ready but slow to answer (server)?
   For the server, profile a fresh `metab` serving the demo home and compare the first
   call with the second.
   A first call that is slow is a cold cost in that process, such as a lazy import, a
   validator build, or a child process starting, that the server can pay before anyone
   asks. `profile_metab.py` runs one under cProfile and says how to profile one request.

5. **Fix in parallel.** Defects with different causes are independent fixes.
   Give each one its own branch and agent, stacked on the app’s branch under test.
   Point `GUI_DEMO_METAB` at a fix’s worktree to film it before it merges.
   Never edit the worktree a running take serves.
   It serves the browser files from source, so an edit made mid-take changes the film.

6. **Refilm** after the fixes, and repeat until `verify` passes every check and the
   frames look clean.

## Layout

| Path | Holds |
| --- | --- |
| `scenarios/README.md` | The scenario format: the record, every field and verb, and how to edit and regenerate |
| `scenarios/quick.md` | The quick click-through: Files, Quick Search, pull request #974 and its Changes, Home |
| `scenarios/transitions.md` | The two transitions the camera experiments film |
| `scenarios/targets.yaml` | Metabrowser’s target map: names to selectors, readiness waits, busy states |
| `scenarios/*.schema.yaml` | The JSON Schemas SoftSchema validates the records with, generated from `core/scenario.mjs` |
| `core/` | The shared core: scenario loading, the track, the pointer and typing models, the injected page helper, the stage’s state, frame arithmetic, encoding profiles |
| `backends/chrome/` | The web backend: Chrome over raw CDP, the driver both backends use, and Chrome’s two cameras |
| `backends/macos/` | The native backend: the host that runs the app’s web view (`apps/macos/webkit-gate/driver/Drive.swift`), its window camera, and its snapshot camera |
| `stage/` | The compositor page, with cli-animate’s seek contract |
| `corpus.mjs` | The application half: the corpus, the demo home, and the server |
| `take.mjs`, `render.mjs`, `verify.mjs`, `setup.mjs`, `make.mjs` | The pipeline |
| `audit.mjs` | The loading audit, over a take’s `busy` and `fetch` records |
| `profile_metab.py` | `metab` under cProfile, for tracing a slow first request to its cause |
| `exp*.mjs`, `native-pairs.mjs`, `results/` | The experiments and their committed results |
| `tests/` | Tests of the pure core, run by `make test` (`tests/test_gui_demo_js.py`, `tests/test_gui_demo_softschema.py`) |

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

## Borrowed Files

These are ported from fdu’s `packages/cli-animate` at commit `9d6dba3c`, changed only as
far as a port from TypeScript to JavaScript with JSDoc needs, so consolidation is a
diff. Each names its source in its header.
Borrowed code is folded back into cli-animate when the core is extracted.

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

- Experiment 7: the same drive protocol behind a DEBUG channel in the real app, to film
  its own title bar, menus, and folder chooser.
- Extract the core and fold the borrowed files back into cli-animate
  ([Code Sharing](../../docs/project/research/research-2026-11-29-gui-demo-videos.md#code-sharing-with-fdus-cli-animate)).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
