# Metabrowser website

Edit [index.md](index.md) for the homepage copy, example repositories, demo order, and
captions. The first example and the first tab are the defaults without JavaScript.
Each demo key names a WebP still and a matching MP4.

Update the [repository Quick Start](../README.md#quick-start) and
[installation guide](../docs/guide-installation.md) when publishing a release.
The homepage reads the disk image, release link, minimum macOS version and browser
command from Quick Start.
The build checks them against the guide.
Check signing, supported Macs and first-run setup against the published release.
The app version in a development checkout can precede publication.

## Preview

From the repository root, run `make website` and open `website/dist/index.html`. Set
`WEBSITE_OUTPUT` to build into a different directory.
For a preview with HTTP byte ranges, serve that directory on loopback.
The [builder](build.py) renders the homepage, [documentation index](../docs/README.md)
and [installed manuals](../src/metabrowser/cli/help_topics.py) as KPress pages.
It also publishes Quick Start, What It’s Built For, Built-In Views, and Scale from the
repository README together as `docs/quick-start.html`. The [inventory](manuals.py) maps
each manual to a file in `docs/` under the output directory.
A link to repository-only material opens GitHub.
Build from the checkout with the locked dependencies.
The reader needs only static files.

Edit shared appearance in [the app stylesheet](../src/metabrowser/static/styles.css).
The regions marked `standalone:start` include the theme and document rules.
Those marked `standalone:controls` put native controls inside the site header or
interactive example, where they take precedence over prose links.
The app and static pages use the same Public font compiler and document options.
Keep [site.css](site.css) for site layout.
Run `node explorations/gui-demo/website/check.mjs http://127.0.0.1:PORT/` against the
preview to compare tab geometry, colors, hover and focus with the app in Chrome.

The checkout includes [posters](posters/). Without a local film set, each tab shows its
still and the longer video link uses the
[README demo](../docs/demos/metabrowser-demo.json).
Pass `WEBSITE_MEDIA` or keep the reviewed set in the ignored `website/media/` directory
to get looping clips and the full walkthrough.
The build requires the entire set once a directory is supplied.
Only the selected clip loads, and the walkthrough loads on request.

## Record the Sources

Follow the [vidtk setup](../explorations/gui-demo/README.md#run-it), then record the
three takes the [edit list](film.py) uses:

```shell
make demo DEMO=quick-macos-frame
make demo DEMO=pulse-macos-frame
make demo DEMO=pulls-macos-frame
```

These commands keep the takes under `attic/gui-demo/` and prepare the public
`jlevy/metabrowser` corpus at the checkout’s HEAD, with file modification times from Git
history. Use `DEMO_FLAGS=--setup` when the Pulls cache needs rebuilding.
Keep these takes. The editor selects shots by time from the recorded frames.

The [capture script](../explorations/gui-demo/website/capture.mjs) records the
additional scenes from an already-prepared localhost server.
It opens an isolated Chrome session, waits for the selected view, and saves numbered
lossless frames at double resolution.
Serve only public examples, using the
[demo corpus isolation](../explorations/gui-demo/corpus.mjs) for a disposable home,
cache, configuration, state, and private log storage.
Set `TMPDIR` to writable scratch storage for Chrome profiles.

| Scene | Server preparation |
| --- | --- |
| `treemap` | Serve `jlevy/flowmark` at `7dfd0421`. |
| `document` | Serve `tests/e2e/docs` from `jlevy/kpress` at `ab0a790e`. Its `index.md` supplies Tables, Math, and Mermaid. |
| `grouping` | Serve a copy of the public Metabrowser corpus files, preserving their Git-derived modification times and excluding `.git`. |
| `pulls` | Serve the public Metabrowser demo checkout with `.git`. Prepare the All list and the rendered documents for [#1353](https://github.com/jlevy/metabrowser/pull/1353) and [#974](https://github.com/jlevy/metabrowser/pull/974), then enable **Work offline**. |
| `network` | Serve a public GitHub checkout online with a signed-in `gh`. Open Pulls and Issues, refresh a public PR, and confirm the Network timeline has visible `gh api` calls. Keep the private event log under the demo home so its displayed path starts with `~/`. |

For example, serve the prepared Flowmark checkout, then capture from another terminal:

```shell
uv run --frozen metab serve "$FLOWMARK" --no-open --port 4890
make website-capture SCENE=treemap PORT=4890
```

Repeat with each scene and its prepared server.
`website-capture` writes a new `SCENE` subdirectory under `WEBSITE_CAPTURES`, defaulting
to `attic/gui-demo/website/captures`, and refuses to overwrite an existing capture.
Move a previous capture aside or choose another capture root before a retake.
The capture scene is `document` and its finished film is `documents`.

To add a view, name its actions in the capture script, give it a time range and a poster
time in the edit list, and add a caption to the Markdown.
Pick a frame that explains the action even when motion is disabled.
Move the pointer off controls before holds.
Capture scrolls at the delivery frame rate.
Treemap and Grouping redraw in one paint, so the editor dissolves between the settled
states. The cuts also shorten waits and slow some gestures.
Measure performance separately from the edited footage.
Review the still and the whole recording for private paths, credentials, and errors.

## Make the Edits

Check sources and tools before encoding, then render the cuts, walkthrough, and WebP
posters and build the local site:

```shell
make website-media-check
make website-media
```

`website-media-check` reports missing or empty frames, cuts outside the recorded
timeline, and missing tools.
Encoding requires FFmpeg with libx264 and `cwebp`. `WEBSITE_MASTERS` defaults to
`attic/gui-demo`, `WEBSITE_CAPTURES` to `attic/gui-demo/website/captures`,
`WEBSITE_MEDIA` to `website/media`, and `WEBSITE_OUTPUT` to `website/dist`. Override
these Make variables to use another local source or output directory.

For posters without video encoding, run `make website-posters`, or select one with
`make website-posters FILM=treemap`. The output defaults to
`attic/gui-demo/website/posters`. Override it with `WEBSITE_POSTERS`. The
[edit list](film.py) names the film keys.

To render a selected clip directly:

```shell
uv run --frozen python website/film.py --masters attic/gui-demo \
  --captures attic/gui-demo/website/captures --output website/media treemap
```

Use the same paths as the Make overrides when working elsewhere.
Regenerate the walkthrough with `make website-media` after changing a cut.
Keep raw frames, takes, and local video sets outside Git.

## Deployment

Use [the Render Blueprint](render.yaml) with the repository root as build context.
It builds the still gallery until a reviewed movie set is staged at build time.
The local media commands do not upload recordings or change a release.
For a future media release, use the existing `demos` release and follow
[Publishing a Demo From a Release](../docs/dev-workflow.md#publishing-a-demo-from-a-release),
with the website integration described in the
[site plan](../docs/project/specs/active/plan-2026-12-30-metabrowser-website.md).
Deploy only the site output directory.
Its HTML revalidates and the files in `assets/` use content hashes for long-lived
caching.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
