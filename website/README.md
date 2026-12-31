# Metabrowser website

Edit [index.md](index.md) for the homepage copy, example repositories, demo order, and
captions. The first example and the first tab are the defaults without JavaScript.
Each demo key names a WebP still and a matching MP4.

## Preview

From the repository root, run `make website` and open `website/dist/index.html`. Set
`WEBSITE_OUTPUT` to build into a different directory.
For a preview with HTTP byte ranges, serve that directory on loopback.
The [builder](build.py) compiles the app’s Public fontset and reads its theme tokens and
icons directly from the app sources.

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
Enable **Work offline** before recording.

```shell
uv run --frozen metab serve "$FLOWMARK" --no-open --port 4890
node explorations/gui-demo/website/capture.mjs treemap 4890 "$CAPTURES/treemap"
```

To add a view, name its actions in the capture script, give it a time range and a poster
time in the edit list, and add a caption to the Markdown.
Pick a frame that explains the action even when motion is disabled.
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
