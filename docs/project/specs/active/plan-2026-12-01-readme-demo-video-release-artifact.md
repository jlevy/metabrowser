# Feature: The Demo Video as a Release Artifact and the README’s Lead

**Date:** 2026-12-01 (last updated 2026-12-02)

**Author:** Drafted with LLM assistance (Claude Opus 5.5) for the maintainer’s review

**Status:** Draft, for the maintainer’s review.
The publish path (Phase 1) is in the pull request stacked on this one, and runs through
vidtk, the demo video toolkit, which pull request #1016 vendors.
The first recording goes on the `demos` release, at the maintainer’s word of 2026-12-02
(Phase 2). The recording comes from the GUI demo toolkit stack (#979, #987, #989,
#1014). The bead for this plan is `mb-44an`.

## Overview

The GUI demo toolkit (`explorations/gui-demo/`, draft pull request #989) films the real
app from a scenario file, renders a lossless master, derives a web MP4 and a GIF from
it, and runs `verify`, which fails a video on any of its checks, `loading` included.
The README’s video is the quick scenario, `scenarios/quick.md`, filmed on the native
backend with the window frame (`backend: macos`, `frame: true`,
`output: quick-macos-frame`): the app’s own web view in a native window, filmed by
ScreenCaptureKit, with the macOS title bar and border drawn around it.
The video is the window alone, edge to edge, with its rounded top corners on white: no
margin, shadow, chapter title, key badges, or captions (`video.overlays: false`). The
take passes all nine `verify` checks with no busy state shown: 25.8 s, 2400 × 1704 at 60
fps, an 11.8 MB web MP4, a 9.5 MB animated WebP at the capture’s 60 fps, and a 15.4 MB
GIF at 50 fps, the most a GIF plays.

This plan puts that video at the top of `README.md`, in place of
`images/screenshot-files.jpg`, **without adding any of its files to the repository**.
The animated WebP the README shows, the GIF that browsers without WebP fall back to, the
still PNG a reader who asks for reduced motion sees, and the MP4 linked below the image
are all assets of a GitHub release of their own, `demos`. Each recording is a set whose
file names carry its content’s digest, so a new recording adds new files and nothing a
README names is ever replaced.
The tree keeps only a small declaration of the set’s names, sizes, and SHA-256 digests,
and the README’s embed names the set in each URL. It follows the sibling repository fdu,
which declares its MP4 by digest and attaches it with `make release-demo`, and goes one
step further: fdu commits its README GIF, and this plan does not.

## Goals

- The README opens with the demo, playing inline without a click, linked to the
  full-resolution video.
- No demo media in the repository: a recording costs no clone any bytes, and
  re-recording is free of repository growth.
- An old commit’s README keeps showing its own recording, because its URLs name a set
  that is never replaced.
- One command publishes a prepared recording and, once the release serves every file,
  writes the declaration and the README’s embed; a check confirms the README matches the
  declaration and the release serves the declared bytes.
- The README never names a file that is not public: it changes only after the release
  serves the whole set.
- Everything a viewer can read in the video passes this repository’s public-hygiene
  rules, the same rules the text files pass.

## Non-Goals

- Filming in CI. Filming the framed video needs a Mac with macOS 14.4 or later, Xcode’s
  Swift toolchain, Chrome for the render, ffmpeg, a signed-in `gh`, and about a gigabyte
  of scratch space; it stays a local release-preparation step.
- Re-recording on every release.
  A recording is redone when what it shows changed (see [Re-Recording](#re-recording)).
- Changing either release flow, beyond letting an app release’s asset check admit the
  demo’s files. The demo is attached to a release that already exists (see
  [Which Release](#which-release)).
- The PyPI page. PyPI already shows the README’s images broken, since they are relative
  `images/...` paths; a release URL is no regression there, and this plan does not fix
  it.
- The toolkit’s future.
  Pull request #1014 plans to move it into its own package, vidtk (`jlevy/vidtk`, npm
  `vidtk`), with the maintainer’s approval; this plan only uses the recording it has
  made, and re-records with vidtk.

## Background

### How fdu Does It

| Piece | fdu | Where |
| --- | --- | --- |
| README copy | `docs/media/fdu-demo.gif`, 1.4 MB, in the tree | `README.md` |
| Declaration | `docs/media/fdu-demo.json`: exactly `asset`, `size`, `sha256`, parsed strictly | commit `f5b5ac4b` |
| Video | `fdu-demo.mp4` on the release, never committed: each 4 MB recording would grow every clone | `release-process.md`, “The Demo Video” |
| Attach | `make release-demo` uploads to the draft, checks GitHub’s digest, reuses the previous release’s copy by digest when there is no new recording | `scripts/release/maintainer.py` |
| Gate | Preflight checks the declaration; the announcement publishes the draft only when it holds the video as declared; releases are immutable | `tests/release/test_maintainer.py`, `test_announce.py` |
| Link | The GIF links to a preview attachment before release, then to the tagged release asset | commit `a0f8796f` |

### How GitHub Serves a Release Asset

Verified on 2026-12-01:

- `https://github.com/jlevy/metabrowser/releases/download/<tag>/<file>` answers 302 to
  `release-assets.githubusercontent.com`, which serves every asset as
  `application/octet-stream` with `content-disposition: attachment` and no `nosniff`,
  whatever content type was recorded at upload.
- GitHub’s Markdown renderer leaves github.com image URLs as they are, not proxied
  through its image proxy.
  github.com’s Content Security Policy lists `release-assets.githubusercontent.com` in
  `img-src` but not in `media-src`.
- Chromium shows a GIF served with exactly those headers in an `<img>`: the 50 fps GIF
  loaded at 1200 × 852 from a local server sending `application/octet-stream` and
  `attachment`, because browsers sniff image formats in `<img>`. On 2026-12-02 Chromium
  showed the 60 fps WebP from the same server the same way, in a bare `<img>` and as a
  `<picture>` source; Safari’s check is in Phase 2. A `<picture>` chooses its source by
  format support, not by a failed load, so the GIF does not cover a browser that
  supports WebP but refuses one served as a download.
- GitHub keeps `<picture>`, `<source type>`, and `<source media>` in a README, wrapped
  in its own `<themed-picture>`, and removes a `<video>` that points at a release asset;
  it never autoplays a video.

So **an image can be embedded from a release, and a video can only be linked**: a
`<video>` cannot play a release asset on github.com, and a click on the MP4 link
downloads it. This is what lets the README’s animated copy leave the tree, which fdu’s
guide assumed it could not (“an image shown inline cannot come from one”).

### What Is Different Here

- **A Mac makes it.** The native backend runs the app’s web view in a host built from
  `apps/macos` (`apps/macos/webkit-gate/driver/Drive.swift`) and films only the host’s
  own window, through `SCShareableContent.currentProcess`, which needs no Screen
  Recording grant on macOS 14.4 and later.
  The host shows its window at the top left of the screen for the take’s length and
  never takes focus. The render still composes on Chrome.
- **Release flow.** The CLI release is created already published (`gh release create`,
  [Publishing](../../../dev-publishing.md#agent-operated-releases)), from any machine.
  The macOS app’s release is built and drafted on a Mac, and the owner approves the
  draft before it is published
  ([macOS App Releases](../../../dev-publishing.md#macos-app-releases)). Immutable
  releases are off today (`gh api repos/jlevy/metabrowser/immutable-releases` reports
  `"enabled": false`) and are planned on before the app’s first release (O5 in the
  [macOS publishing plan](plan-2026-11-16-macos-app-publishing.md)). On 2026-12-01 there
  is no `macos-v*` release; the newest is the CLI’s `v0.15.0`, published 2026-11-30,
  Latest, mutable, with no assets.
- **Assets.** An app release attaches exactly the disk image and its checksum today:
  `release_facts` in `apps/macos/scripts/check-release-lib.sh` refuses anything else.
  It must admit the demo’s four files.
- **The film shows the README.** The quick scenario’s second chapter opens `README.md`
  from the filmed commit.
  Once the README leads with the demo, every take films the previous demo playing inside
  the README: a recursive picture, and a region that changes on every frame.
- **Hygiene.** The film shows this repository at the filmed commit, pull request #974,
  and the Pulls list’s newest open pull requests.
  `verify`’s `hygiene` check covers the machine’s paths, user, and host, but not
  `devtools/public_hygiene.py`’s private names and private issue prefixes.

### Measured Sizes

Encoded on 2026-12-01 and 2026-12-02 from the framed take’s lossless master (2400 ×
1704, 60 fps, 25.8 s, 109 MB; branch `claude/gui-demo-native` at `1cdb439fe`) with the
toolkit’s palette and scaling settings.
The window is 1200 × 820 CSS pixels at scale 2, light theme, plus the native title bar,
so 1× is 1200 × 852.

| Delivery | Size | Note |
| --- | --- | --- |
| Web MP4, 2400 × 1704, 60 fps, CRF 16 (the toolkit’s `web` profile) | 11.8 MB | H.264 High 5.1; what `verify`’s `delivery` check covers |
| GIF, 1200 × 852, 50 fps (the toolkit’s `gif` profile) | 15.4 MB | 15,352,200 bytes; 2 cs, the shortest GIF delay browsers play as encoded |
| GIF, 1200 × 852, 33⅓ fps | 12.3 MB | 3 cs |
| GIF, 1200 × 852, 25 fps | 9.7 MB | The `gif` profile before commit `3a8fc7984` on pull request #989 |
| **Animated WebP, 1200 × 852, 60 fps, quality 90** | **9.5 MB** | 9,524,316 bytes, 433 stored frames (libwebp_anim merges unchanged ones), encoded in 46 s; the README’s image |
| Animated WebP, 1200 × 852, 50 fps, quality 90 | 8.4 MB | 8,363,864 bytes, 371 frames; the first choice, before the maintainer asked for the higher rate |
| Animated WebP, 1200 × 852, 50 fps, quality 80 | 6.2 MB | No visible fringing on UI text either, but less margin |
| Animated WebP, 1200 × 852, 50 fps, lossless | 26.2 MB | Rejected: larger than the GIF |
| **Still, the first frame, 1200 × 852, PNG** | **0.48 MB** | 484,377 bytes; the README’s image under reduced motion |
| Poster still, 1200 × 852, JPEG | 0.17 MB |  |

A framed take leaves its frames (163 MB after pruning), the 109 MB master, the 81 MB
kept cache, and the deliveries under `attic/gui-demo/`, and peaks higher while it films:
ScreenCaptureKit delivers up to 880 MB of frames before they are pruned.

## Design

### Approach

**The README embeds an animated WebP from the `demos` release, falls back to the GIF
where a browser lacks WebP, and links the MP4 on the same release.** Nothing but a
declaration is committed.

#### Format and Embedding

With nothing committed, size no longer costs the repository; it costs each reader who
opens the README.

| Option | Plays without a click | README load | Repository cost | Verdict |
| --- | --- | --- | --- | --- |
| **Animated WebP on the release, 1200 px, 60 fps, quality 90, with the GIF as its fallback** | **Yes** | **9.5 MB** | **None** | **Chosen: about 60% of the GIF’s bytes at a higher frame rate, true colour, and shown by every current browser** |
| GIF alone on the release, 1200 px, 50 fps (the toolkit’s `gif` profile) | Yes | 15.4 MB | None | Kept as the fallback only: nearly twice the bytes, and 256 colours a frame |
| GIF or WebP committed in the tree (fdu’s choice) | Yes | as above | Each re-record grows every clone for good | Rejected: the maintainer wants no demo media in the repository |
| MP4 as a GitHub user attachment, shown as GitHub’s inline player | No: a click starts it | First frame only | None | Rejected: an attachment is uploaded through the web page, with no API, and capped at 10 MB on free plans |
| MP4 on the release in a `<video>` | No | n/a | None | Impossible: github.com’s `media-src` does not list the release-asset host |
| Poster still linking to the video | No | 0.17 MB | None | Rejected: the README would lead with a still again |

The WebP is lossy at quality 90 with 4:2:0 chroma; on a crop of the first keyframe the
UI text shows no visible fringing at quality 80 or 90, and 90 keeps the margin.
At 60 fps the WebP keeps every captured frame; a GIF cannot, since browsers play a delay
under 2 cs as 10 cs, so the fallback stays at 50 fps.
This recording’s WebP was encoded from its master by hand, before vidtk had a WebP
profile; vidtk now makes the WebP, the GIF, and the still from the scenario’s `video`
settings, which the quick scenario pins to these values.
The window’s rounded top corners sit on white, which matches GitHub’s light theme and
shows as two small white corners in its dark theme.

`vidtk embed --write` writes the embed between `<!-- vidtk:metabrowser-demo -->`
comments, and `vidtk check` fails a README whose block strays from its declaration.
`vidtk guide github` gives the form and the reasons:

- a `<picture>` whose first source is the reduced-motion still, since a browser takes
  the first `<source>` that matches, then the WebP, then the GIF as its `<img>`, with
  the scenario’s title as the alt text;
- the MP4 linked on its own line below, not around the picture: a click on the image
  would download the video, and GitHub moves the `<img>` out of a linked `<picture>`;
- absolute URLs that name the set, so each commit’s README shows the recording it
  declared and nothing replaces it.

#### Storage

| Where | What |
| --- | --- |
| `docs/demos/metabrowser-demo.json` | The declaration vidtk writes, at its default path: the set’s manifest (its id, and each file’s name, size, and SHA-256), its `base_url`, and the `release` label |
| The `demos` release | Each set’s `metabrowser-demo-<set>.webp`, `.gif`, `.png`, and `.mp4`, and its manifest, `.json`, where `<set>` is the first 12 hex digits of a SHA-256 over the files’ digests |
| `attic/gui-demo/quick-macos-frame/` | The take, the master, the deliveries, and the prepared sets; git ignores it |

`images/screenshot-files.jpg` goes when the README’s demo arrives: only the README uses
it. History keeps it.

#### Publishing a Recording

vidtk prepares, embeds, checks, and lists sets, and reaches no host.
`explorations/gui-demo/demo.mjs` runs the GitHub steps, the Makefile names them, and
[Publishing a Demo From a Release](../../../dev-workflow.md#publishing-a-demo-from-a-release)
has the loop:

```shell
make demo DEMO=quick-macos-frame     # film, deliver, verify
make demo-prepare DEMO=quick-macos-frame DEMO_ARGS='--repo jlevy/metabrowser --tag demos'
make release-demo                    # upload, read back over HTTP, then embed
make demo-check-release              # the release serves every declared file
make release-demo-prune CONFIRM=1    # later: delete the sets no README names
```

`make release-demo` refuses a missing, draft, or immutable release before it sends
anything. It uploads only the files the release lacks, never with `--clobber`, and
refuses a file of the set’s name that holds other bytes.
Only once vidtk reads every file of the set back over plain HTTP, by size and SHA-256,
does it run `vidtk embed --write`. Rerunning it after a failed upload finishes the same
set.

`make demo-check`, in CI’s demo job, holds the README’s block to the declaration offline
and fails when Git tracks demo media.
`make demo-check-release` reads the declared set from the release; it is not in CI,
which should not fail on GitHub’s availability.

#### Which Release

**Every recording goes on `demos`, a published release of its own that holds only demo
sets.** A version’s release would serve no better: an immutable one takes no new files,
and an app release’s asset check expects only its disk image and checksum.
`demos` is created once with `gh release create demos --latest=false`, and is never a
draft, immutable, or Latest.
`make release-demo` refuses it if it is any of the first two.

The first recording was filmed on 2026-12-01, on the toolkit’s branch
(`claude/gui-demo-native` at `1cdb439fe`), and the README it films is that branch’s,
which shows `images/screenshot-home.png` from commit `7ab670902`, a commit pull request
#989 is reverting. The maintainer judged the take representative of the web app as well
as the macOS app, and wants it up now rather than at the app’s first release, which has
no date. A test upload put four fixed-name files on the CLI’s `v0.15.0` on 2026-12-02;
they are deleted once `main`’s README embeds the set on `demos`.

The declaration and the README change in one commit, after the release serves the set,
so `main` never names a file that is not public.

#### Re-Recording

A recording is redone in a release’s preparation when that release changes something the
video shows, and otherwise kept; the README keeps pointing at its set.
A take that cannot pass `verify` at release time does not block the release: the README
keeps the previous set, and each failure gets a bead.
The rule that a failing take never ships holds either way.

When the app changes between releases, the video can break in two ways:

- **A target stops matching.** A changed selector fails the take at release time.
  `make demo-check` catches a scenario or target map that no longer parses, but not a
  selector the DOM no longer has.
  The same scenario runs on the Chrome backend, so a journey audit in CI’s Chrome tier
  would catch that on the pull request that causes it; see
  [Open Questions](#open-questions).
- **The picture goes stale.** Nothing marks it, so a release that changes what the video
  shows re-records it.

#### The Toolkit

The toolkit is now vidtk, vendored at `vendor/vidtk` (#1016) until it is on npm.
It makes the WebP, the GIF, and the still from a scenario’s `video` settings, and holds
every publishing step that needs no host; `vidtk guide github` documents GitHub hosting,
and Metabrowser keeps only the `gh` commands.

#### Public Hygiene

The video shows only public material: this public repository at the filmed commit,
merged pull request #974, and the titles of open pull requests on a public repository.
The take’s server runs with `HOME` set to the demo home, so the header reads `~/src`.
Its risks and their guards:

| Risk | Guard |
| --- | --- |
| A path, user, or host name of the filming machine | `verify`’s `hygiene` check, already |
| A private name or private issue prefix in an open pull request’s title or body | For this recording, `devtools/public_hygiene.py`’s rules, run once over every visible-text dump and caption in the take: 79 fields, about 383,000 characters, no findings on 2026-12-02. For a re-record, the same rules in vidtk’s `verify` |
| The filming Mac’s desktop, other windows, or notifications | ScreenCaptureKit films only the host’s own window, and the host draws the title bar in-process with the sharing indicator hidden |
| The person’s own pointer or keys during a take | The host drops every input event it did not make, and the receipt counts them (`host.dropped`) |
| An uncommitted file | The corpus is a clone of HEAD; nothing uncommitted is in it |
| The media are binaries that `make public-hygiene` cannot read | The text dumps cover everything a frame shows, and the declaration pins the bytes that were checked |
| A new published artifact | Declared by SHA-256, and read back over HTTP by vidtk before the README names it, as `SUPPLY-CHAIN-SECURITY.md` asks of every binary artifact |

The publish path adds no dependency: it uses `gh`, which the release steps already use,
and vidtk, which #1016 vendors.

The take passed all nine of `verify`’s checks, `hygiene` among them, which covers the
filming machine’s paths, user, and host.

### Components

| Component | Change | State |
| --- | --- | --- |
| `explorations/gui-demo/demo.mjs` | `--release`, `--check-release`, and `--prune`, the GitHub steps | Stacked pull request |
| `Makefile` | `release-demo`, `demo-check-release`, and `release-demo-prune` | Stacked pull request |
| `tests/test_demo_release.py` | The GitHub steps against stand-ins for `gh` and vidtk | Stacked pull request |
| [Development](../../../dev-workflow.md) | The publishing loop’s steps and the release | Stacked pull request |
| `README.md`, `docs/demos/`, `images/` | The demo’s embed and declaration replace `images/screenshot-files.jpg` | Stacked pull request |

### API Changes

None. No route, kind, model, or persisted state changes, so the CLI parity rules do not
apply.

## Implementation Plan

### Phase 1: The Publish Path

- [x] vidtk’s `prepare`, `embed`, `check`, and `referenced` (vidtk#3), vendored at
  `vendor/vidtk` (#1016).
- [x] `demo.mjs --release`, `--check-release`, and `--prune`, and their tests.
- [x] `make release-demo`, `make demo-check-release`, and `make release-demo-prune`.
- [x] The loop in
  [Publishing a Demo From a Release](../../../dev-workflow.md#publishing-a-demo-from-a-release).

### Phase 2: The First Recording, on `demos`

- [x] Choose the format: an animated WebP at 60 fps and quality 90, the GIF as its
  fallback, a still for reduced motion, and the MP4 linked below the picture.
- [x] Run the public-hygiene rules over the take’s visible text.
- [x] Chromium shows the WebP and the GIF in an `<img>` and a `<picture>` when they are
  served as `application/octet-stream` with `attachment` (2026-12-02).
- [ ] Safari, the same test.
- [ ] Create the `demos` release, prepare the take’s set, run `make release-demo`, then
  `make demo-check-release`.
- [ ] Confirm on github.com that the set renders, and commit the declaration and the
  README’s embed in place of `images/screenshot-files.jpg`.
- [ ] Once `main` embeds the set, delete the test upload’s four files from `v0.15.0`
  with `gh release delete-asset`.
- [ ] A changelog fragment, if the maintainer counts the README’s demo as user-visible.

### Phase 3: Re-Recording

- [ ] Re-record with `make demo` when a release changes what the video shows, publish it
  with Phase 2’s loop, and prune the old set with `make release-demo-prune` once `main`
  embeds the new one.

## Testing Strategy

- `tests/test_demo_release.py` runs the real `demo.mjs` in a scratch repository against
  stand-ins for `gh` and vidtk.
  `--release` uploads only the files the release lacks, never with `--clobber`, embeds
  only after vidtk’s check passes, leaves the README alone when it fails, and refuses a
  missing, draft, or immutable release and a held file with other bytes before it sends
  anything. `--prune` deletes nothing without `--confirm`, and with it exactly the files
  of the sets vidtk lists.
- vidtk’s own tests cover `prepare`, `embed`, `check`, and `referenced` (vidtk#3).
- By hand, once: the rendered README on a branch, on desktop and mobile web, in Chromium
  and Safari, and the MP4 link.

## Rollout Plan

The publish path and the first recording land together, in the stacked pull request.
The README keeps its screenshot until `make release-demo` has read the whole set back
from `demos`. If an upload fails, rerunning `make release-demo` finishes the same set,
and nothing names it until then.

## Open Questions

1. **Where the click goes.** A release asset downloads rather than plays.
   Should each recording also be uploaded once as a GitHub attachment, which plays in
   the browser, and the README link to that instead?
   It is a manual browser upload each time.
2. **A failing take at release time.** The plan keeps the previous recording and files
   beads rather than blocking the release.
   Should a failing take block it instead?
3. **The Markdown chapter.** Which document should the quick scenario open instead of
   the README, once vidtk re-records it?
4. **A journey audit in CI.** Should CI’s Chrome tier run the quick scenario without a
   camera on every pull request, to catch a broken selector before release time?
5. **PyPI.** The README is the package’s long description, and PyPI’s image proxy
   refuses an image served as `application/octet-stream`, so a release-hosted demo shows
   as a broken image there.
   Should the images be GitHub attachments instead, which are served as images
   (uploading one from the command line needs gh 2.99 or later), or should the build
   leave the demo out of the long description?

## References

- fdu: `docs/project/guides/release-process.md` (“Attach the demo video”, “The Demo
  Video”), `scripts/release/maintainer.py`, `tests/release/test_maintainer.py`,
  `tests/release/test_announce.py`, and commits `f5b5ac4b`, `2a643cfd`, `4ef6f94f`,
  `a0f8796f`.
- The GUI demo toolkit, `explorations/gui-demo/README.md` on pull request #989 (“Run
  It”, “Review a Take”, “Native Findings”), and the research brief,
  `docs/project/research/research-2026-11-29-gui-demo-videos.md` on pull request #979.
  Neither is on `main` yet.
- The toolkit’s extraction into vidtk, pull request #1014.
- [Publishing](../../../dev-publishing.md), the app release runbook in
  [the macOS app README](../../../../apps/macos/README.md), and the
  [macOS publishing plan](plan-2026-11-16-macos-app-publishing.md).
- [Supply-chain security](../../../../SUPPLY-CHAIN-SECURITY.md).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
