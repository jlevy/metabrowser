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

## Record a feature

Keep the original [vidtk takes](../explorations/gui-demo/README.md#run-it) for the
quick, pulse, and pull request demos.
The [edit list](film.py) selects shots by time in each take.
Use the [capture script](../explorations/gui-demo/website/capture.mjs) for additional
views. It opens an isolated Chrome session, waits for the selected view, and saves
numbered lossless frames at double resolution.

Serve only public examples, with a disposable home and private log storage.
The capture script names the input repositories and revisions.
For example, serve a Flowmark checkout, then record its treemap from another terminal.
For `pulls`, use the Metabrowser demo checkout with the All list and documentation for
[#1353](https://github.com/jlevy/metabrowser/pull/1353) and
[#974](https://github.com/jlevy/metabrowser/pull/974) in its demo cache.
Enable **Work offline** for that scene.
For Network, use an online public checkout with a signed-in GitHub CLI. Refresh a public
PR and inspect the GitHub API calls before recording.
Check that no private activity appears in the log.

```shell
uv run --frozen metab serve "$FLOWMARK" --no-open --port 4890
node explorations/gui-demo/website/capture.mjs treemap 4890 "$CAPTURES/treemap"
```

To add a view, name its actions in the capture script, give it a time range and a poster
time in the edit list, and add a caption to the Markdown.
Pick a frame that explains the action even when motion is disabled.
Move the pointer off controls before holds.
Capture scrolls at the delivery frame rate.
Treemap and Grouping redraw in one paint, so the editor dissolves between the settled
states. The cuts also shorten waits and slow some gestures.
Measure performance separately from the edited footage.
Review the still and the whole recording for private paths, credentials, and errors.

## Make the edits

Point `TAKES` at the directory holding the original demo folders and `CAPTURES` at the
parent of the additional frame directories.
Run the editor with FFmpeg and `cwebp` installed.

```shell
uv run --frozen python website/film.py --masters "$TAKES" --captures "$CAPTURES" --output "$FILMS"
make website WEBSITE_MEDIA="$FILMS"
```

Pass a demo name at the end to update that cut, or `--posters-only` to extract
screenshots without encoding.
Regenerate `walkthrough` after changing an individual cut.
Copy reviewed WebP files to `website/posters/` for the fallback gallery.
Keep the raw frames and video sets outside Git.

## Publish

Use [the Render Blueprint](render.yaml) with the repository root as build context.
It builds the still gallery until the reviewed movie set is staged at build time.
Publish only the output directory.
Its HTML revalidates and the files in `assets/` use content hashes for long-lived
caching. Verify the media release, preview, and domain separately as described in the
[site plan](../docs/project/specs/active/plan-2026-12-30-metabrowser-website.md).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
