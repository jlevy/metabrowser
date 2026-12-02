# Feature: The Demo Video as a Release Artifact and the README’s Lead

**Date:** 2026-12-01 (last updated 2026-12-02)

**Author:** Drafted with LLM assistance (Claude Opus 5.5) for the maintainer’s review

**Status:** Draft, for the maintainer’s review.
The publish path and its check (Phase 1) are in the pull request stacked on this one.
The first recording (Phase 2) goes on the CLI’s `v0.15.0` now, at the maintainer’s word.
Re-recording (Phase 3) waits for the toolkit to become its own package, vidtk, which the
extraction plan in pull request #1014 describes.
The recording comes from the GUI demo toolkit stack (#979, #987, #989). The bead for
this plan is `mb-44an`.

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
are all assets of a GitHub release.
The tree keeps only a small declaration of their names, sizes, and SHA-256 digests, and
the README names the tagged release in each URL. It follows the sibling repository fdu,
which declares its MP4 by digest and attaches it with `make release-demo`, and goes one
step further: fdu commits its README GIF, and this plan does not.

## Goals

- The README opens with the demo, playing inline without a click, linked to the
  full-resolution video.
- No demo media in the repository: a recording costs no clone any bytes, and
  re-recording is free of repository growth.
- An old commit’s README keeps showing its own recording, because its URLs name a tag.
- One command attaches a verified recording to an existing release, named by its tag,
  and writes the declaration; a check confirms the README matches the declaration and
  the published release holds the declared bytes.
- The README never names an asset that is not public: the declaration is committed only
  once its release is published and holds the bytes.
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
  [Publishing](../../../publishing.md#agent-operated-releases)), from any machine.
  The macOS app’s release is built and drafted on a Mac, and the owner approves the
  draft before it is published
  ([macOS App Releases](../../../publishing.md#macos-app-releases)). Immutable releases
  are off today (`gh api repos/jlevy/metabrowser/immutable-releases` reports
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

**The README embeds an animated WebP from the release, falls back to the GIF where a
browser lacks WebP, and links the MP4 on the same release.** Nothing but a declaration
is committed.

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
The toolkit has no WebP profile yet, so this recording’s WebP was encoded from its
master by hand; the profile arrives with vidtk (#1014). The publish path takes the files
it is given. The window’s rounded top corners sit on white, which matches GitHub’s light
theme and shows as two small white corners in its dark theme.

The README embeds a `<picture>` and links the MP4 on its own line below it, every URL
naming the tag:

```html
<picture><source media="(prefers-reduced-motion: reduce)" srcset="https://github.com/jlevy/metabrowser/releases/download/v0.15.0/metabrowser-demo.png"><source srcset="https://github.com/jlevy/metabrowser/releases/download/v0.15.0/metabrowser-demo.webp" type="image/webp"><img src="https://github.com/jlevy/metabrowser/releases/download/v0.15.0/metabrowser-demo.gif" alt="Metabrowser’s macOS app opening a folder’s overview, a document, a file, Quick Search, and a pull request’s changes"></picture>

[Watch the demo as an MP4 video](https://github.com/jlevy/metabrowser/releases/download/v0.15.0/metabrowser-demo.mp4)
*Metabrowser on its own repository, in the macOS app, recorded in real time.*
```

A browser takes the first `<source>` that matches, so the reduced-motion still comes
first.
The link is not around the picture: a click on the image would download the video.

The caption says what the film is: the app’s web view in a native window, which is what
the app runs. Phase 2 settles its exact words against what the host draws.
The URLs name the release that holds the recording, not `releases/latest`, so each
commit’s README shows the recording it declared, and a later release that keeps the
recording needs no copy of it.
`releases/latest` would not work anyway: it follows whichever release is Latest, which
need not hold the demo, and app releases are published with `--latest=false`.

#### Storage

| Where | What |
| --- | --- |
| `images/metabrowser-demo.json` | The declaration, a JSON object with exactly `release` (the tag, such as `v0.15.0` or `macos-v0.1.0`) and `assets`, which holds exactly `webp`, `gif`, `still`, and `video`, each with exactly `name`, `size`, and `sha256` (lowercase hex); anything else is refused |
| The release named by `release` | `metabrowser-demo.webp`, `metabrowser-demo.gif`, `metabrowser-demo.png`, and `metabrowser-demo.mp4`, attached once |
| `attic/gui-demo/` | The take, the master, and the deliveries until they are attached; git ignores it |

`images/screenshot-files.jpg` goes when the README’s demo arrives: only the README uses
it. History keeps it.

#### Publishing a Recording

`devtools/demo_video.py` holds the publish path and both checks, and the Makefile names
them:

```shell
make release-demo RELEASE=v0.15.0 \
  DEMO_WEBP=attic/gui-demo/quick-macos-frame.60fps-q90.webp \
  DEMO_GIF=attic/gui-demo/quick-macos-frame.gif \
  DEMO_STILL=attic/gui-demo/quick-macos-frame.still.png \
  DEMO_VIDEO=attic/gui-demo/quick-macos-frame.mp4
make demo-check                                  # offline; part of make lint-check
make demo-check-release                          # online: the release holds the declared bytes
```

`make release-demo` checks each file’s format (a WebP `RIFF` header, a GIF header, a PNG
signature, an MP4 `ftyp` box) and computes its size and SHA-256. It attaches to the
release the tag names, draft or published, and never creates, publishes, or deletes a
release. It refuses a release that already holds an asset of that name with other bytes,
since it never passes `--clobber`; one that already holds the same bytes is left as it
is. It uploads with `gh release upload`, then reads the release back and requires
GitHub’s recorded size and `sha256:` digest to match before it writes the declaration
and points the README’s demo URLs at the release.
A refused or interrupted upload is recovered with `gh release delete-asset` and a rerun,
which works on a draft and on a published release that is not immutable.

`make demo-check` runs in `make lint-check` on any machine, without the network:

- the declaration, when present, parses strictly;
- the README holds exactly one `<picture>` as above, whose sources and fallback are the
  declared images’ URLs on the declared release, and names the MP4’s URL exactly once;
- the README names no other `metabrowser-demo` file, by any URL or path, and none at all
  when no declaration is committed; comments and code blocks, which no reader sees, are
  ignored;
- git tracks no `metabrowser-demo` media file.

`make demo-check-release` reads the declared release with `gh release view` and requires
it to be published, since a draft’s assets are not public, and each declared asset to be
uploaded with the declared size and digest.
It runs before the declaration is committed and in post-release verification; it is not
in CI, which should not fail on GitHub’s availability.

#### Which Release

**The first recording goes on the latest published release: the CLI’s `v0.15.0`.** It
was not made for that release.
It was filmed on 2026-12-01, after `v0.15.0` was published, on the toolkit’s branch
(`claude/gui-demo-native` at `1cdb439fe`), and the README it films is that branch’s,
which shows `images/screenshot-home.png` from commit `7ab670902`, a commit pull request
#989 is reverting. The maintainer judged the take representative of the web app as well
as the macOS app, and wants it up now rather than at the app’s first release, which has
no date. `v0.15.0` is mutable and holds no assets, so attaching to it changes nothing
else about it.

**A later re-record goes on the release it is made for:**

- An app release (`macos-v*`) is built and drafted on a Mac, which filming needs, so the
  recording is attached to the draft before the owner publishes it, and keeps working
  once immutable releases are on.
- A CLI release (`v*`) is created already published, so a re-record for one is attached
  after publication, which works only while the release is mutable.
  Once immutable releases are on, a CLI re-record waits for an app release instead.

Nothing about an app release stops it holding the demo, except its own asset check:
`release_facts` requires exactly the disk image and its checksum.
It now also admits the demo’s four files, all or none, and leaves their bytes to
`make demo-check-release`, so the app’s check keeps owning the image and the demo’s
check owns the demo.

The order for an app release, given immutable releases:

1. The app release’s draft is created (step 5 of the
   [App Release Checklist](../../../publishing.md#app-release-checklist)).
2. `make release-demo` attaches the recording to the draft and writes the declaration
   and the README’s URLs in the working tree.
3. The owner approves and publishes the draft as usual.
4. A short pull request commits the declaration and the README; `make demo-check` passes
   in CI, and `make demo-check-release` passes locally.

For a published release such as `v0.15.0`, step 1 and step 3 fall away: the owner says
yes to the upload itself, and the pull request follows it.
Either way the declaration lands after publication, so `main` never names an asset that
is not public yet. The tagged commit does not declare its own demo, which nothing needs:
the README on `main` and every later commit carry the declaration.

#### Re-Recording

A recording is redone in a release’s preparation when that release changes something the
video shows, and otherwise kept; the README keeps pointing at the release that recorded
it. A take that cannot pass `verify` at release time does not block the release: the
release keeps the previous recording, and each failure gets a bead.
The rule that a failing take never ships holds either way.

When the app changes between releases, the video can break in two ways:

- **A target stops matching.** A changed selector fails the take at release time.
  `make.mjs --check` catches a scenario or target map that no longer parses, but not a
  selector the DOM no longer has.
  The same scenario runs on the Chrome backend, so a journey audit in CI’s Chrome tier
  (the toolkit’s `audit.mjs`, no camera) would catch that on the pull request that
  causes it; see [Open Questions](#open-questions).
- **The picture goes stale.** The caption and URLs name the release, so a stale video
  says so.

#### The Toolkit

The toolkit is still an exploration on pull request #989. Pull request #1014 plans to
move it into its own package, vidtk, which the maintainer has approved building.
Re-recording waits for vidtk, which is to bring what release-time filming needs: a WebP
profile, a build check for the native host, a prerequisite and disk check, the
repository’s public-hygiene rules in `verify`, and a Markdown chapter that does not film
the README.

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
| A new published artifact | Declared by SHA-256 and checked against GitHub’s recorded digest after upload, as `SUPPLY-CHAIN-SECURITY.md` asks of every binary artifact |

The publish path adds no dependency: it uses `gh`, which the release steps already use.
The toolkit’s own dependencies, `yaml` and `zod` among them, are only transitive here
through tryscript today; they become vidtk’s declared dependencies (#1014), not this
repository’s.

The take passed all nine of `verify`’s checks, `hygiene` among them, which covers the
filming machine’s paths, user, and host.

### Components

| Component | Change | State |
| --- | --- | --- |
| `devtools/demo_video.py` | `publish`, `check`, and `check --release` | Stacked pull request |
| `Makefile` | `release-demo`, `demo-check` (in `lint-check`), `demo-check-release` | Stacked pull request |
| `apps/macos/scripts/check-release-lib.sh` | `release_facts` admits the demo’s four files, all or none | Stacked pull request |
| `tests/test_demo_video.py`, `apps/macos/scripts/test-release-logic.sh` | The declaration, the README check, the publish path with a stand-in `gh`, and the app check’s new case | Stacked pull request |
| [Publishing](../../../publishing.md) | The demo steps of an app release | Stacked pull request |
| `README.md`, `images/` | The demo’s embed and declaration replace `screenshot-files.jpg` | Phase 2 |

### API Changes

None. No route, kind, model, or persisted state changes, so the CLI parity rules do not
apply.

## Implementation Plan

### Phase 1: The Publish Path

- [x] `devtools/demo_video.py` with `publish`, `check`, and `check --release`, and its
  tests.
- [x] `make release-demo`, `make demo-check` in `make lint-check`, and
  `make demo-check-release`.
- [x] `release_facts` admits the demo’s assets, with cases in
  `apps/macos/scripts/test-release-logic.sh`.
- [x] [Publishing](../../../publishing.md): the demo steps of an app release.

### Phase 2: The First Recording, on `v0.15.0`

- [x] Choose the format: an animated WebP at 60 fps and quality 90, the GIF as its
  fallback, a still for reduced motion, and the MP4 linked below the picture.
- [x] Run the public-hygiene rules over the take’s visible text.
- [x] Chromium shows the WebP and the GIF in an `<img>` and a `<picture>` when they are
  served as `application/octet-stream` with `attachment` (2026-12-02).
- [ ] Safari, the same test.
- [ ] With the maintainer’s yes, delete the test upload’s 50 fps `metabrowser-demo.webp`
  from `v0.15.0` with `gh release delete-asset`, run `make release-demo RELEASE=v0.15.0`
  with the take’s WebP, GIF, still, and MP4, then `make demo-check-release`.
- [ ] Confirm on github.com that the release’s WebP renders in an `<img>`, then a pull
  request commits the declaration and the README’s embed in place of
  `images/screenshot-files.jpg`.
- [ ] A changelog fragment, if the maintainer counts the README’s demo as user-visible.

### Phase 3: Re-Recording with vidtk

- [ ] Once vidtk (#1014) can film the quick scenario with its WebP profile, host build
  check, and hygiene rules in `verify`, and makes this plan’s format choices its
  defaults, with GitHub embedding documented in its own help, re-record in the next
  release that changes what the video shows, and attach it as
  [Which Release](#which-release) says.

## Testing Strategy

- `tests/test_demo_video.py`: the declaration is refused with a missing, extra, or
  mistyped field; the README check fails on a URL with another tag or asset, a missing
  embed, and a demo URL without a declaration; `publish` with a stand-in `gh` uploads
  once to a draft or a published release, leaves a release that already holds the bytes
  alone, and refuses other bytes already attached, a file that is not a WebP, GIF, PNG,
  or MP4, and an upload GitHub reports with another digest; `check --release` passes on
  a published release with matching assets, and names a draft and each asset missing,
  not uploaded, or of another size or digest.
- `apps/macos/scripts/test-release-logic.sh`: a release with the image, its checksum,
  and all four demo files passes `release_facts`; one with only some of them, or any
  other extra, is refused.
- `check --release` was run against fdu’s `v0.6.0` release, whose `fdu-demo.mp4` matches
  fdu’s own declaration, as a real release’s assets.
- By hand, once: the rendered README on a branch, on desktop and mobile web, in Chromium
  and Safari, and the link after the first release.

## Rollout Plan

The publish path lands with no user-visible change.
The README keeps its screenshot until the demo is attached to `v0.15.0` and a pull
request commits the declaration.
If the attach step fails, the partial asset is deleted with `gh release delete-asset`
and nothing names it: the README changes only after `make demo-check-release` passes.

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
- [Publishing](../../../publishing.md), the app release runbook in
  [the macOS app README](../../../../apps/macos/README.md), and the
  [macOS publishing plan](plan-2026-11-16-macos-app-publishing.md).
- [Supply-chain security](../../../../SUPPLY-CHAIN-SECURITY.md).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
