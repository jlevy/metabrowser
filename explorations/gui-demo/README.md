# GUI Demo Videos

**Status:** Metabrowser’s adapter for [vidtk](https://github.com/jlevy/vidtk), the demo
video toolkit extracted from this exploration’s spike.
The scenarios check offline in CI (`make demo-check`). The pinned vidtk films the Chrome
demos; the macOS demos wait for its macOS layer.

vidtk films a scenario, renders it, and verifies every frame.
This folder holds what is Metabrowser’s own: the scenarios, the target map that turns
their names into selectors, the corpus and demo home a take serves, and the list of
demos the repository makes.
vidtk is a submodule at `vendor/vidtk` until it is released on npm; the
[development guide](../../docs/development.md#demo-videos) says how to work with it.

## Run It

You need what `node vendor/vidtk/dist/src/cli/main.js doctor` names (Node, Google
Chrome, and ffmpeg; for the macOS backend, macOS 14.4 or later and Xcode’s Swift
toolchain), a signed-in `gh`, and this checkout’s `.venv/bin/metab` from `make install`.

```shell
make demo-check
make demo DEMO=quick-macos-frame
make demo DEMO=quick-chrome DEMO_FLAGS=--setup DEMO_ARGS='--set pointer.seed=9'
```

`make demo-check` dry-runs every demo through vidtk: each scenario, its target map, and
its settings load, and vidtk’s checks find no problem.
It also holds the README’s demo block to the set `images/metabrowser-demo.json` declares
(`vidtk check`). It starts no server, browser, or host.

`make demo DEMO=NAME` makes one demo.
It clones the corpus, fills the demo cache once if none is kept (or when
`DEMO_FLAGS=--setup` asks), serves the corpus with `metab`, and runs `vidtk make` into
`attic/gui-demo/NAME/`. `DEMO_ARGS` go to `vidtk make` as they are, so `--set` changes
any setting for one run.
A take reads GitHub through the developer’s signed-in `gh`, as the product is used;
`DEMO_FLAGS='--github cache'` serves pull requests from the kept cache alone, and the
product then says on each that it could not refresh it.

`make demo-prepare DEMO=NAME DEMO_ARGS='--repo jlevy/metabrowser --tag demos'` readies a
made demo for publishing, as the
[development guide](../../docs/development.md#publishing-a-demo-from-a-release) says.
`demo.mjs`’s `DEMOS` names each demo, its scenario, and the settings and deliveries it
adds:

| Demo | Scenario | Made |
| --- | --- | --- |
| `quick-macos-frame` | [quick.md](scenarios/quick.md) as written | The README take: the native window with its title bar, no overlays, with the WebP, GIF, and still |
| `quick-chrome` | quick.md on Chrome | The same steps in headless Chrome |
| `transitions-chrome` | [transitions.md](scenarios/transitions.md) as written | The camera comparison on Chrome’s screencast |
| `transitions-macos` | transitions.md on macOS | The camera comparison on the macOS window camera |
| `home-macos-frame` | [home.md](scenarios/home.md) as written | The home screenshot, a still |
| `walkthrough-chrome` | [walkthrough.md](scenarios/walkthrough.md) as written | The longer walk through |

## Scenarios

A scenario is vidtk’s scenario envelope, a Markdown file whose YAML front matter is the
script and whose body is for the people who edit it.
The top-level keys are vidtk’s settings (`window`, `video`, `pointer`, `typing`,
`captions`, `hygiene`, holds) and the scenario’s own fields (`title`, `url`, `targets`,
`steps`). `vidtk schema` prints the JSON Schema and `vidtk settings FILE` each value
with its source. The model is strict, so an unknown key is an error that names it.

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
(the server). `node vendor/vidtk/dist/src/cli/main.js audit attic/gui-demo/NAME/*.take`
lists, step by step, the busy states the page showed and the reads it made again.
For the server, `profile_metab.py` runs `metab` under cProfile:

```shell
uv --config-file uv.toml run --frozen python explorations/gui-demo/profile_metab.py \
  OUT.prof DIR --no-open --port PORT
```

Point `GUI_DEMO_METAB` at another worktree’s `.venv/bin/metab` to film a fix before it
merges, and never edit the worktree a running take serves.

## Layout

| Path | Holds |
| --- | --- |
| `scenarios/` | The scenarios and the target map |
| `demo.mjs` | The demos, the offline check, the run around `vidtk make`, and `demo-prepare` |
| `corpus.mjs` | The corpus (this repository at HEAD), the demo home in the user’s cache directory, its kept cache, and the `metab` server |
| `profile_metab.py` | `metab` under cProfile, for tracing a slow first request |

Output goes to `attic/gui-demo/`, which Git ignores.
The demo home is outside the checkout (`DEMO_HOME` in `corpus.mjs`), and
`METABROWSER_GUI_DEMO_HOME` moves it.

## Research Record

The toolkit this adapter replaces, its experiments, and the findings that shaped vidtk
are in the spike pull requests, not on `main`:
[#987](https://github.com/jlevy/metabrowser/pull/987) and
[#989](https://github.com/jlevy/metabrowser/pull/989) hold gui-demo’s toolkit, its
experiments 1 to 6 with their results, and the research brief
`docs/project/research/research-2026-11-29-gui-demo-videos.md`;
[#1014](https://github.com/jlevy/metabrowser/pull/1014) holds the plan for vidtk.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
