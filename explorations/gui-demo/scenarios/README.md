# Scenario Format

Status: current.

A scenario is one Markdown file that says what the demo does and how its video is made.
Its YAML frontmatter holds the script in a fixed, validated shape; its body is prose for
the people who read and edit it, such as the video’s purpose, what each part shows, and
notes for whoever changes it.
Changing the video means editing the file and running one command; nothing else needs
touching. The files are plain text and the commands are plain `node`, so a person or any
agent can use them.

## Record Format

Scenarios are [SoftSchema](https://github.com/jlevy/softschema) artifacts, the
repository’s convention for a record with a structured payload and prose beside it:

```yaml
---
title: Metabrowser in 30 seconds
softschema:
  contract: metabrowser.guidemo:Scenario/v1
  schema: scenario.schema.yaml
  envelope: scenario
  status: enforced
scenario:
  video: { backend: chrome }
  target: { open: $DEMO_CORPUS, window: { width: 1200, height: 820, scale: 2, theme: light } }
  # ... every field below
  steps: [...]
---
Prose for readers goes here.
```

- The `softschema` block names the contract, the schema file, the envelope key, and the
  status. The loader requires the contract and envelope above.
- Everything the program reads lives under the `scenario` envelope; the frontmatter
  `title` repeats `scenario.title` for readers and tools, and the loader refuses a
  mismatch.
- The Markdown body is never parsed.
  Write in it freely; put anything a program must act on in the YAML.
- `scenario.schema.yaml` is the JSON Schema of the envelope, generated from the zod
  model in `core/scenario.mjs` by `core/scenario-schema.mjs` (`--write` regenerates it,
  `--check` fails if it is stale, and a test runs the check).
  The model is strict: an unknown key is an error that names it.
  Change the model, then regenerate; never edit the schema by hand.
- [targets.yaml](targets.yaml) is a pure-YAML artifact of contract
  `metabrowser.guidemo:Targets/v1`, with its own generated `targets.schema.yaml`. Its
  whole document, less the `softschema` block, is the payload.
- Both engines accept every file: the Node loader validates with the zod model, and
  `softschema validate FILE --require structural` validates with the schema
  (`tests/test_gui_demo_softschema.py`). After writing or hand-editing a file,
  `softschema repair FILE` fixes what it can.

The pipeline around the scenarios is described in the [gui-demo README](../README.md).

## Edit and Regenerate

```shell
# Validate the file and every name in it; starts no browser. Exits nonzero on any error.
node explorations/gui-demo/make.mjs explorations/gui-demo/scenarios/quick.md --check

# Regenerate the video the file describes: setup if the cache is missing, take, render, verify.
node explorations/gui-demo/make.mjs explorations/gui-demo/scenarios/quick.md
```

A successful run ends with `verify ok` and prints the video’s path.
Each flag overrides one `video:` field for one run: `--backend`, `--camera`, `--frame`
or `--no-frame`, `--out NAME`. `--github live|cache` chooses whether the take reaches
GitHub, and `--setup` refills the demo cache first.
To change what the video shows, edit `steps`; to change how it is filmed, edit `video`.
The take is the same for the same file, because the pointer and typing are seeded.

The steps also run alone: `take.mjs SCENARIO` honours the same `video:` block and flags,
and `render.mjs` and `verify.mjs` read a finished take.

## Top-Level Fields

| Field | Meaning |
| --- | --- |
| `title` | The video’s title, recorded in the take’s receipt. Required. |
| `video` | How the video is made. Optional; see [The video Block](#the-video-block). |
| `target.open` | What the app opens. `$DEMO_CORPUS` is the repository clone `corpus.mjs` serves; `$NAME` expands from the variables the loader passes, and an unset name is an error. |
| `target.window` | `width` and `height` in CSS pixels, device `scale`, and `theme` (`light` or `dark`). |
| `targets` | The target map file, relative to the scenario. |
| `pointer.seed` | Seeds the pointer’s path and pace (`core/pointer.mjs`). |
| `typing.seed`, `typing.wpm` | Seeds the typing rhythm; `wpm` overrides the profile’s pace (`core/typing.mjs`). |
| `captions.min_seconds` | The least time a caption stays up; the default is `CAPTION_SECONDS` in `core/composition.mjs`. Optional. |
| `hygiene.deny` | Strings that must not appear in any frame’s visible text; `verify.mjs` checks them. Optional. |
| `hygiene.allow` | Exact strings, each with the `reason` a reviewer accepts it for, that `verify.mjs` masks before its word rules: the user’s and host’s names and `hygiene.deny`. The path rules read the text unmasked, so no allowance passes a home path. Optional. |
| `lead_in`, `tail` | Seconds filmed before the first step and after the last. Optional. |
| `steps` | The script, at least one step. |

## Steps

A step does at most one action, waits for the page to settle, and holds.
Every field is optional, and a step with none of the action verbs only waits and holds.

| Field | Argument | Effect |
| --- | --- | --- |
| `click` | target reference | Moves the pointer to the target along a human path and presses. |
| `hover` | target reference | Moves the pointer there and rests. |
| `type` | text | Types the characters on a US keyboard at the seeded pace. |
| `key` | key name | Presses one key: a name from `NAMED_KEYS` in `backends/chrome/driver.mjs` (`Enter`, `Escape`, `Tab`, arrows), or a single character. A letter is that key pressed alone, so `T` is the key `t`, never Shift. |
| `scroll` | `{over: target reference, by: pixels}` | Wheels over the target. |
| `wait` | wait reference | What must hold before the step ends. Without one, an action waits for `settled`: the page showed a change and then stood still. |
| `hold` | seconds | The one timed pause, after the wait, so the viewer can read. |
| `caption` | text | A caption shown from the step’s start, for at least `captions.min_seconds`; `verify` fails one the next caption replaces sooner. |
| `chapter` | title | Starts a named chapter at the step. |
| `zoom` | `{to: target reference, scale: 1 to 4}` or `out` | Zooms the video onto a target after the wait, or back out. `out` needs an earlier zoom in. |
| `label` | text | A name for the step in the receipt and for the scenario’s tests. |
| `only` | `chrome` or `macos` | Runs the step on that backend alone. |

A step has at most one of `click`, `hover`, `type`, `key`, and `scroll`. Captions,
chapters, and zooms are text on the finished video; the page never sees them.
An `Enter` key right after a `type` step is preceded by a human pause (`enterPause` in
`core/typing.mjs`).

## Targets and Waits

A step names things; [targets.yaml](targets.yaml) turns the names into selectors and
readiness conditions, so a UI change is fixed there and a name the file lacks fails
`--check`. A reference is a name, or a name with arguments: `tree.row(docs)` is the
target `tree.row` with `$1` set to `docs`. Arguments are plain text, split at commas,
and none may hold a comma or a parenthesis.
`--check` fails a reference that supplies fewer arguments than the target uses.

The map has these sections, each commented in the file:

- `opened`: waits that must hold before a take starts.
- `targets`: a CSS selector string, `{selector, nth, at, under}` (the nth match, pressed
  at a fraction of its box; `under` names a layer drawn over it that takes its input,
  such as a treemap’s viewport, so a press there reaches it), or
  `{role, name, within, at}` (an accessible role and name inside a container).
- `waits`: conditions built from `present` selectors, `absent` selectors,
  `absent_visible` selectors (no match on screen), and `text` pairs of a selector and a
  string its element must contain, whatever the case.
  A wait that fails to hold within `WAIT_BOUND_MS` (`backends/chrome/driver.mjs`) fails
  the take.
- `regions`: boxes read every frame; a wait resolves only while none of them moves.
- `busy`: selectors that mean loading; a hold must show none.

## The video Block

Every field is optional.

```yaml
video:
  backend: macos   # chrome (default) or macos
  camera: window   # a name take.mjs's cameraNamed accepts
  frame: false     # macos only
  output: quick-macos
```

| Field | Default | Meaning |
| --- | --- | --- |
| `backend` | `chrome` | What runs the app: headless Chrome, or the app’s own web view in the native host (`backends/macos/host.mjs`). |
| `camera` | `jpeg` on chrome, `window` on macos | How frames are captured. The names and their backends are `cameraNamed` in `take.mjs`; a camera of the other backend is an error. |
| `frame` | none | macOS only. `true` selects the window-frame camera, which draws the real macOS title bar; `false` films the web content alone. Setting it on chrome, or against a camera it contradicts, is an error. |
| `overlays` | `true` | Whether the render draws its text overlays: a margin around the window with the chapter and title above it and the key badges and captions below. `false` makes the video the window alone, edge to edge, with only the cursor and its click ripples over it; the scenario’s captions and chapters are then not drawn. Flags `--overlays` and `--no-overlays` override it. |
| `output` | scenario file’s name and backend, such as `quick-chrome` | The video’s base name, written under `attic/gui-demo/` as `NAME.mp4`, with the take beside it in `takes/NAME`. |
| `still` | none | A still instead of a video: the PNG, a path down from the repository’s root with no segment starting with a dot, that the take’s last moment is written to, the window alone on a transparent background with room for its shadow and no cursor, caption, or badge. `make.mjs` then renders and checks the still and makes no video. [home.md](home.md) makes a screenshot of the app’s home this way. |

A flag of `make.mjs` or `take.mjs` overrides its field for one run.
Overriding the backend discards the block’s camera, frame, and output, which belonged to
the other backend; overriding the camera discards the block’s frame, and overriding the
frame discards the block’s camera, so a flag never collides with what it replaces.
`resolveVideo` in `core/scenario.mjs` holds these rules.

## Seeds and Repeatability

`pointer.seed` and `typing.seed` fix the pointer’s paths and the typing’s timing, so a
take repeats. Change a seed to get a different but equally human take.
A scenario that opens a pull request the cache lacks needs `--setup` once, online.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
