# Feature: The Demo Video as a Release Artifact and the README’s Lead

**Date:** 2026-12-01 (last updated 2026-12-01)

**Author:** Drafted with LLM assistance (Claude Opus 5.5) for the maintainer’s review

**Status:** Draft, for the maintainer’s review.
Nothing is implemented.
The plan builds on the GUI demo toolkit stack (#979, #987, #989), which the epic
`mb-qzgp` lands first.
The bead for this plan is `mb-44an`. Revised for the maintainer’s correction that the
README’s video films the whole native macOS window, title bar and border included, and
measured on that framed take.

## Overview

The GUI demo toolkit (`explorations/gui-demo/`, draft pull request #989) films the real
app from a scenario file, renders a lossless master, derives a web MP4 and a GIF from
it, and runs `verify`, which fails a video on any of its checks, `loading` included.
The README’s video is the quick scenario, `scenarios/quick.md`, filmed on the native
backend with the window frame (`backend: macos`, `frame: true`,
`output: quick-macos-frame`): the app’s own web view in a native window, filmed by
ScreenCaptureKit, with the macOS title bar and border drawn around it.
The video is the window alone, edge to edge, with its rounded top corners on white: no
margin, shadow, chapter title, key badges, or captions (`video.overlays: false`).
Overlays stay available for later videos.
The take passes every `verify` check with no busy state shown: 25.8 s, 2400 × 1704 at 60
fps, an 11.8 MB web MP4 and a 15.4 MB GIF at 50 fps.

This plan makes that video part of the release that records it and puts it at the top of
`README.md`, in place of `images/screenshot-files.jpg`. It follows the sibling
repository fdu, which shows a GIF in its README, declares its MP4 by size and SHA-256 in
the tree, and attaches the MP4 to the GitHub release with `make release-demo`. Most of
fdu’s design carries over.
What differs comes from four facts: a GUI video is much larger than a terminal one, the
framed video can only be made on a Mac with the host built from `apps/macos`, the CLI’s
release flow publishes in one step, and the video films this repository’s own README.

## Goals

- The README opens with the demo, playing inline without a click, linked to the
  full-resolution video.
- One command films, renders, verifies, and writes the README copy and the declaration;
  it writes nothing unless `verify` passes every check.
- The tree holds only a small README copy and a declaration; the MP4 is a release asset,
  pinned by size and SHA-256.
- The release that records a new video attaches it before the release is public, so the
  flow works once immutable releases are on.
- A check in `make lint-check` keeps the README, the declaration, and the README copy
  consistent, and runs in CI without a Mac, Chrome, or ffmpeg.
- Everything a viewer can read in the video passes this repository’s public-hygiene
  rules, the same rules the text files pass.

## Non-Goals

- Filming in CI. Filming the framed video needs a Mac with macOS 14.4 or later, Xcode’s
  Swift toolchain, Chrome for the render, ffmpeg, a signed-in `gh`, and about a gigabyte
  of scratch space; it stays a local release-preparation step.
- Re-recording on every release.
  A recording is redone when what it shows changed (see [Re-Recording](#re-recording)).
- Changing the CLI’s release flow.
  The video rides on the macOS app’s release (see [Which Release](#which-release)).
- The PyPI page. PyPI resolves no relative image, so the README’s image is already absent
  there; this plan does not change that.
- Extracting the toolkit’s core into fdu’s cli-animate, which the research brief keeps
  as a later step.

## Background

### How fdu Does It

| Piece | fdu | Where |
| --- | --- | --- |
| README copy | `docs/media/fdu-demo.gif`, 1.4 MB, in the tree | `README.md` line 21 |
| Declaration | `docs/media/fdu-demo.json`: exactly `asset`, `size`, `sha256`, parsed strictly | commit `f5b5ac4b` |
| Video | `fdu-demo.mp4` on the release, never committed: each 4 MB recording would grow every clone | `release-process.md`, “The Demo Video” |
| Attach | `make release-demo` uploads to the draft, checks GitHub’s digest, reuses the previous release’s copy by digest when there is no new recording | `scripts/release/maintainer.py` |
| Gate | Preflight checks the declaration; the announcement publishes the draft only when it holds the video as declared; releases are immutable | `tests/release/test_maintainer.py`, `test_announce.py` |
| Link | The GIF links to a preview attachment before release, then to the tagged release asset | commit `a0f8796f` |

fdu’s guide also records why the video cannot be the inline image: GitHub serves a
release asset as a download (`application/octet-stream` with
`Content-Disposition: attachment`).

### What Is Different Here

- **Size.** fdu’s GIF is a terminal at 1234 × 922 that changes in small regions.
  Metabrowser’s quick video scrolls a rendered document and zooms the whole window, so
  every frame changes widely: its GIF is 9.7 MB at 25 fps against fdu’s 1.4 MB.
- **A Mac makes it.** The native backend runs the app’s web view in a host built from
  `apps/macos` (`apps/macos/webkit-gate/driver/Drive.swift`) and films only the host’s
  own window, through `SCShareableContent.currentProcess`, which needs no Screen
  Recording grant on macOS 14.4 and later.
  The host shows its window at the top left of the screen for the take’s length and
  never takes focus. The render still composes on Chrome.
  ScreenCaptureKit delivers 850 to 880 MB of frames per quick take, pruned to 295 to 344
  MB right after it (the toolkit’s README, “Native Findings”).
- **Release flow.** The CLI release is created already published (`gh release create`,
  [Publishing](../../../publishing.md#agent-operated-releases)), from any machine.
  The macOS app’s release is built and drafted on a Mac, and the owner approves the
  draft before it is published
  ([macOS App Releases](../../../publishing.md#macos-app-releases)). Immutable releases
  are off today (`gh api repos/jlevy/metabrowser/immutable-releases` reports
  `"enabled": false`) and are planned on before the app’s first release (O5 in the
  [macOS publishing plan](plan-2026-11-16-macos-app-publishing.md)).
- **Assets.** A CLI release attaches nothing; PyPI holds the package.
  An app release attaches exactly the disk image and its checksum, `release_assets` in
  `apps/macos/scripts/check-release-lib.sh`. Neither needs the video copied onto every
  release as fdu does.
- **The film shows the README.** The quick scenario’s second chapter opens `README.md`
  from the filmed commit.
  Once the README leads with the demo, every take films the previous demo playing inside
  the README: a recursive picture, and a region that changes on every frame, which costs
  bytes in every delivery.
- **Hygiene.** The film shows this repository at its HEAD, pull request #974, and the
  Pulls list’s newest open pull requests.
  `verify`’s `hygiene` check covers the machine’s paths, user, and host, but not
  `devtools/public_hygiene.py`’s private names and private issue prefixes.

### Measured Sizes

Encoded on 2026-12-01 from the framed take’s lossless master (2400 × 1704, 60 fps, 25.8
s, 109 MB; branch `claude/gui-demo-native` at `1cdb439fe`) with the toolkit’s palette
and scaling settings.
The window is 1200 × 820 CSS pixels at scale 2, light theme, plus the native title bar,
so 1× is 1200 × 852. GitHub reports the repository at 73,367 KB
(`gh api repos/jlevy/metabrowser --jq .size`).

| Delivery | Size | Note |
| --- | --- | --- |
| Web MP4, 2400 × 1704, 60 fps, CRF 16 (the toolkit’s `web` profile) | 11.8 MB | H.264 High 5.1; what `verify`’s `delivery` check covers |
| MP4, 2400 × 1704, 30 fps, CRF 18 | 9.2 MB |  |
| MP4, 1200 × 852, 30 fps, CRF 20 | 3.5 MB |  |
| GIF, 1200 × 852, 50 fps (the toolkit’s `gif` profile) | 15.4 MB | 15,352,200 bytes; 2 cs, the shortest GIF delay browsers play as encoded |
| GIF, 1200 × 852, 33⅓ fps | 12.3 MB | 3 cs |
| GIF, 1200 × 852, 25 fps | 9.7 MB | The `gif` profile before commit `3a8fc7984` on pull request #989 |
| GIF, 1200 × 852, 20 fps | 8.5 MB |  |
| GIF, 960 × 682, 20 fps | 6.0 MB |  |
| GIF, 800 × 568, 20 fps | 4.5 MB |  |
| Animated WebP, 1200 × 852, 50 fps, quality 80 | 6.3 MB |  |
| Animated WebP, 1200 × 852, 50 fps, quality 75 | 5.6 MB |  |
| Animated WebP, 1200 × 852, 25 fps, quality 80 | 4.2 MB |  |
| Animated WebP, 1200 × 852, 20 fps, quality 75 | 3.1 MB |  |
| Animated WebP, 1600 × 1136, 25 fps, quality 80 | 6.0 MB |  |
| Poster still, 1200 × 852, JPEG | 0.17 MB |  |

A framed take leaves its frames (163 MB after pruning), the 109 MB master, the 81 MB
kept cache, and the deliveries under `attic/gui-demo/`, and peaks higher while it films:
ScreenCaptureKit delivers up to 880 MB of frames before they are pruned.

## Design

### Approach

**The README shows an animated WebP from the tree, linked to the MP4 on the macOS app
release that recorded it.** The MP4 is declared by digest in the tree, as fdu’s is, and
attached to the app’s draft release before the owner approves it.

#### Format and Embedding

| Option | Plays without a click | README load | Clone growth per re-record | Scriptable | Verdict |
| --- | --- | --- | --- | --- | --- |
| GIF in the tree at full width, 50 fps (fdu’s format; the toolkit’s `gif` profile) | Yes | 15.4 MB | 15.4 MB | Yes | The fallback: smooth, but two and a half times the WebP |
| GIF in the tree at 800 px, 20 fps | Yes | 4.5 MB | 4.5 MB | Yes | Text too soft for a GUI; 256 colours band the app’s tinted surfaces |
| **Animated WebP in the tree at 1200 px, 50 fps** | **Yes** | **6.3 MB** | **6.3 MB** | **Yes** | **Chosen** |
| MP4 as a GitHub user attachment, shown as GitHub’s inline player | No: a click starts it | First frame only | None | No: an attachment is uploaded through the web page, with no API, and capped at 10 MB on free plans | Rejected as the embed |
| Poster still linking to the video | No | 0.17 MB | 0.17 MB | Yes | Rejected: the README would lead with a still again |
| MP4 committed in the tree | Depends on GitHub’s sanitizer | n/a | 11.8 MB | Yes | Rejected for the reason fdu gives: Git keeps every version |
| Animated image as a user attachment | Yes | as its format | None | No | Rejected: not reproducible from the tree, and not checkable by a tree-only check |

An animated WebP plays at the GIF’s 50 fps and full 1200-pixel width in 6.3 MB, against
the GIF’s 15.4 MB, with full colour instead of a 256-colour palette.
The window’s rounded top corners sit on white, which matches GitHub’s light theme and
shows as two small white corners in its dark theme.
A WebP could carry those corners on a transparent background instead, as the toolkit’s
framed still (`scenarios/home.md`) does; that is left for later, since the video is
filmed without a margin or shadow.
Current browsers decode WebP, and a WebP in Markdown should render as an ordinary image,
but this plan has not seen GitHub do so.
The first implementation step checks it on a branch’s rendered README, on the desktop
and mobile web, before anything else is built on it.
If it does not hold, the fallback is the toolkit’s GIF at 1200 px and 50 fps (15.4 MB).

The README embeds it as fdu does, an image inside a link:

```markdown
[![Metabrowser’s macOS app opening a folder’s overview, a document, a file, Quick
Search, and a pull request’s changes](images/metabrowser-demo.webp)](https://github.com/jlevy/metabrowser/releases/download/macos-v0.1.0/metabrowser-demo.mp4)

*Metabrowser’s macOS app on its own repository, recorded in real time.
Click for the full-resolution video.*
```

The caption says what the film is: the app’s web view in a native window, which is what
the app runs. Phase 1 settles its exact words against what the host draws.
The link names the release that recorded the video, not `releases/latest`, so it always
opens the recording the image shows, and a later release that keeps the recording needs
no copy of it. `releases/latest` would not work anyway: app releases are published with
`--latest=false`. A tagged asset opens as a download, not in the browser; see
[Open Questions](#open-questions).

#### Size

- **Duration.** The README copy is the whole take, 25.8 s, the same recording as the
  MP4, so the link opens what the image shows.
  The quick scenario is already the short cut, and cutting the delivery would drop Quick
  Search and pull requests, which are the point of the video.
  A shorter video is made by editing the scenario, not by cutting the delivery.
- **Resolution.** 1200 × 852, the window at 1×, title bar included.
  GitHub scales it down to the README column.
- **Frame rate.** 50 fps, the toolkit’s GIF rate, so the README copy plays as smoothly
  as the GIF. A GIF delay is whole centiseconds and browsers play 1 cs or less as 10 cs,
  so 2 cs (50 fps) is the fastest a GIF plays as encoded; a WebP’s delays are in
  milliseconds and could go higher, but 50 fps keeps the two equal.
  Quality 75 measured 5.6 MB at 50 fps, about a tenth smaller than quality 80; Phase 1
  picks between them by watching the text in each.
- **Budget.** A constant in the new checker, `README_DEMO_MAX_BYTES`, set from this
  measurement with headroom and documented beside its definition with the table above.
  A re-record that exceeds it fails `make lint-check`. At 6.3 MB, a re-record grows a
  clone by about 9% of today’s repository, which is why [Re-Recording](#re-recording) is
  rare.
- **The release MP4** is the toolkit’s `web` profile unchanged: 2400 × 1704, 60 fps,
  11.8 MB. Keeping the profile means `verify`’s `delivery` check covers exactly the
  bytes attached.

#### Storage

| Where | What |
| --- | --- |
| `images/metabrowser-demo.webp` | The README copy, beside the README’s other images |
| `images/metabrowser-demo.json` | The declaration, a JSON object with exactly `asset` (always `metabrowser-demo.mp4`), `size`, `sha256` (lowercase hex), and `release` (the tag that attaches it, such as `macos-v0.1.0`); anything else is refused |
| The release named by `release` | `metabrowser-demo.mp4`, attached once |
| `attic/gui-demo/` | The take, the master, and the MP4 until it is attached; git ignores it |

`images/screenshot-files.jpg` goes: only the README uses it.
History keeps it. The sdist stops shipping `images/` (`/images/` in
`[tool.hatch.build] exclude` and in `devtools/check_distribution.py`’s repository-only
set), since no installed file reads them and the README copy would otherwise add
megabytes to every sdist.

Unlike fdu, later releases do not carry a copy.
The README links the recording’s own release, and that release keeps the asset for as
long as it exists, so there is nothing to copy forward and no per-release step when the
recording is kept.

#### Regeneration and the Gate

One command makes a recording, on the app release’s preparation branch, on a Mac:

```shell
make demo RELEASE=macos-v0.1.0
```

It builds the native host if it is missing, then runs the toolkit’s `make.mjs --setup`
on the quick scenario, which fills the demo cache, films the branch’s HEAD in the framed
native window, renders, and verifies.
Only when `verify` reports every check passed does it derive the WebP from the same
master, write `images/metabrowser-demo.webp` and `images/metabrowser-demo.json` with
`release: macos-v0.1.0`, and update the README’s link and caption.
The checker reads `verify`’s verdict and the render receipt itself, so a video that
failed a check has no path into the tree.
On success it deletes the take’s frames and the master, keeping the MP4, its receipt,
and the verdict until the release attaches the MP4.

`verify` passing is necessary, not sufficient: “Review a Take” in the toolkit’s README
still applies (watch the frames; trace every defect to its cause).
A take that fails is a defect in the app, fixed in the app, and filmed again.
While a take runs, its window is on the Mac’s screen; nothing else should push to the
repository or edit the checkout it serves.

The tree check, `devtools/demo_video.py check`, runs in `make lint-check` on any
machine, without a Mac, Chrome, or ffmpeg:

- the declaration parses with exactly its four fields;
- the README embeds `images/metabrowser-demo.webp` once, as the link to
  `releases/download/<release>/metabrowser-demo.mp4` with the declaration’s `release`;
- the WebP exists, is an animated WebP, and is within `README_DEMO_MAX_BYTES`;
- no MP4 is tracked anywhere outside the test fixtures;
- the quick scenario passes the toolkit’s static `make.mjs --check`.

#### Which Release

The video is attached to a macOS app release (`macos-v*`):

- Filming needs a Mac and the host built from `apps/macos`, which the app’s release
  already has: it is built, signed, and checked on the owner’s Mac.
- The app’s release already goes tag, draft, owner’s approval, publish, so the video is
  attached to the draft before anything is public, with no change to the flow’s shape,
  and keeps working once immutable releases are on.
- The CLI’s release is agent-operated from any machine and published in one step; it
  stays as it is.

The app’s release gains one step and one check:

1. With the draft created (step 5 of the
   [App Release Checklist](../../../publishing.md#app-release-checklist)),
   `make release-demo RELEASE=macos-vX.Y.Z [DEMO=<the MP4>]`. When the tagged commit’s
   declaration names this release, it checks the file’s size, SHA-256, and MP4 `ftyp`
   box, uploads it to the draft, and checks the digest GitHub records for the asset.
   It is a no-op when the declaration names an earlier release, and refuses a published
   release, a draft holding the asset with other bytes, or a declaration naming a later
   release.
2. `release_assets` in `apps/macos/scripts/check-release-lib.sh` names
   `metabrowser-demo.mp4` exactly when the tag’s declaration names this release, so
   `make macos-check-release` keeps requiring exactly the release’s assets and compares
   the video’s digest with the declaration.
3. The owner’s approval covers the video, as it covers the image and the notes.

`make release-demo` writes only to a draft, which can still be edited or deleted.
If the maintainer would rather the video ride on the CLI’s release, the CLI flow would
have to become tag, draft, publish, as the app’s is; see
[Open Questions](#open-questions).

#### Re-Recording

A recording is redone in an app release’s preparation when that release, or the CLI it
requires, changes something the video shows, and otherwise kept.
A take that cannot pass `verify` at release time does not block the release: the release
keeps the previous recording, and each failure gets a bead.
The rule that a failing take never ships holds either way.

When the app changes between releases, the video can break in two ways:

- **A target stops matching.** A changed selector fails the take at release time.
  `make.mjs --check` in `make lint-check` catches a scenario or target map that no
  longer parses, but not a selector the DOM no longer has.
  The same scenario runs on the Chrome backend, so a journey audit in CI’s Chrome tier
  (the toolkit’s `audit.mjs`, no camera) would catch that on the pull request that
  causes it; see [Open Questions](#open-questions).
- **The picture goes stale.** The caption and link name the release, so a stale video
  says so.

#### Graduating the Toolkit

The epic `mb-qzgp` lands the toolkit as an exploration with its docs and status updated
(`mb-pp3h`). Release use needs more:

- **A stable home.** The pipeline moves from `explorations/gui-demo/` to
  `devtools/gui-demo/`: the scenario, target map, core, both backends, stage, pipeline
  scripts, and tests. The experiments (`exp*.mjs`, `native-pairs.mjs`, `results/`) stay
  in `explorations/gui-demo/` as the record of how the design was chosen.
- **The host’s build.** `make demo` builds the native host from `apps/macos` with the
  repository’s existing Swift build, and checks the built host matches the checkout, so
  a take never runs a stale host.
- **A WebP profile.** `core/profiles.mjs` gains `webp` beside `gif`, with the settings
  and the measurement that set them recorded beside the constant, and `verify`’s
  `delivery` check covers it: dimensions, frame rate, loop, and that it is animated.
- **One set of hygiene rules.** `verify`’s `hygiene` check also runs every dump of
  visible text through `devtools/public_hygiene.py`’s rules, called as a module, not
  copied, so a private name or private issue prefix fails a take exactly as it fails a
  file. The window title the host draws is part of that text.
- **A README chapter that does not film itself.** The quick scenario’s Markdown chapter
  opens a document other than the README, so no take films the previous demo.
  Which document is an open question.
- **A prerequisite check.** `make demo` first checks macOS 14.4 or later, Xcode’s Swift
  toolchain, Node, Chrome, ffmpeg with libx264 and libwebp, a signed-in `gh`, and this
  checkout’s `metab`, and names the one that is missing with how to get it.
- **Disk.** `make demo` says up front how much free space a framed take needs at its
  peak, a constant set from the framed take’s measurement, and refuses to start with
  less.

Filming stays local, on a Mac.
The toolkit’s pure core is already tested in `make test`; the new Python checker and the
attach step are tested there too, with a stand-in `gh`.

#### Public Hygiene

The video shows only public material: this repository at a commit about to be released,
merged pull request #974, and the titles of open pull requests on a public repository.
The take’s server runs with `HOME` set to the demo home, so the header reads `~/src`.
Its risks and their guards:

| Risk | Guard |
| --- | --- |
| A path, user, or host name of the filming machine | `verify`’s `hygiene` check, already |
| A private name or private issue prefix in an open pull request’s title or body | The shared public-hygiene rules, added to `verify` |
| The filming Mac’s desktop, other windows, or notifications | ScreenCaptureKit films only the host’s own window, and the host draws the title bar in-process with the sharing indicator hidden |
| The person’s own pointer or keys during a take | The host drops every input event it did not make, and the receipt counts them (`host.dropped`) |
| The Mac’s appearance settings | The host pins the accent for its process, so a Mac set to Graphite still films coloured traffic lights |
| An uncommitted file | The corpus is a clone of HEAD; nothing uncommitted is in it |
| The video itself is a binary that `make public-hygiene` cannot read | The text dumps cover everything a frame shows, and the declaration pins the bytes that were checked |
| A new published artifact | Declared by SHA-256 and checked against GitHub’s recorded digest after upload, as `SUPPLY-CHAIN-SECURITY.md` asks of every binary artifact |

No new dependency is added: the toolkit uses `yaml` and `zod`, already locked; the host
builds with the app’s own Swift toolchain; Chrome and ffmpeg are host tools the
repository does not install.
The new release step is reviewed in `SUPPLY-CHAIN-SECURITY.md` as a publish-time change.

### Components

| Component | Change |
| --- | --- |
| `devtools/gui-demo/` | The toolkit’s pipeline, moved from `explorations/gui-demo/`, with the `webp` profile, shared hygiene rules, the host build check, and the new README-free Markdown chapter |
| `devtools/demo_video.py` | `check` (tree check), `declare` (writes the WebP, declaration, and README link from a verified take), `attach` (`make release-demo`) |
| `Makefile` | `demo`, `release-demo`; `lint-check` runs `demo_video.py check` |
| `apps/macos/scripts/check-release-lib.sh` | `release_assets` names the video when the tag declares it |
| `images/` | `metabrowser-demo.webp` and `metabrowser-demo.json` added; `screenshot-files.jpg` removed |
| `README.md` | The demo, its link, and its caption replace the screenshot |
| `pyproject.toml`, `devtools/check_distribution.py` | `images/` leaves the sdist |
| `tests/test_demo_video.py` | The checker and the attach step |

### API Changes

None. No route, kind, model, or persisted state changes, so the CLI parity rules do not
apply.

## Implementation Plan

Two phases, each one stack of pull requests.
Phase 1 needs the toolkit stack landed.

### Phase 1: Graduate the Toolkit

- [ ] Render a WebP from the framed take on a scratch branch and confirm the README
  shows and animates it on github.com, desktop and mobile web, in both themes.
  If it does not, switch the plan to the GIF fallback before going on.
- [ ] Move the pipeline to `devtools/gui-demo/`, leaving the experiments in
  `explorations/gui-demo/`; update the toolkit README, the research brief’s links, and
  `tests/test_gui_demo_*.py`.
- [ ] Add the `webp` profile and extend `delivery` to it.
- [ ] Run the public-hygiene rules over the take’s text, window title included, in
  `verify`.
- [ ] Change the quick scenario’s Markdown chapter away from the README.
- [ ] Add the host build, prerequisite, and disk checks to the toolkit’s `make.mjs`.

### Phase 2: The Release Artifact

- [ ] `devtools/demo_video.py` with `check`, `declare`, and `attach`, and its tests.
- [ ] `make demo`, `make release-demo`, and the check in `make lint-check`.
- [ ] `release_assets` and `make macos-check-release` accept the declared video, with
  cases in `apps/macos/scripts/test-release-logic.sh`.
- [ ] `images/` out of the sdist.
- [ ] [Publishing](../../../publishing.md) and the app’s release runbook
  (`apps/macos/README.md`): the `make release-demo` step and a Demo Video section on
  recording, re-recording, and recovering from a refused attach.
- [ ] [Development](../../../development.md): where the toolkit lives and how to run it.
- [ ] A changelog fragment for the native queue (`apps/macos/changelog.d/`): an app
  release that records the demo attaches it as `metabrowser-demo.mp4`.
- [ ] The first recording, in the next app release’s preparation: `make demo`, review
  the take, and replace the README’s screenshot.

## Testing Strategy

- `tests/test_demo_video.py`: the declaration is refused with a missing, extra, or
  mistyped field; the tree check fails on a README link to another release, a second
  embed, an oversized or still WebP, and a tracked MP4; `declare` refuses a take whose
  verdict is not every check passed; `attach` with a stand-in `gh` uploads once, is a
  no-op when the draft holds the declared bytes, and refuses a published release, other
  bytes, and an upload GitHub reports with another digest.
- `apps/macos/scripts/test-release-logic.sh`: a release whose tag declares the video
  requires it with the declared digest; one that does not refuses it.
- The toolkit’s own tests cover the `webp` profile’s arguments and a hygiene failure on
  a private name.
- `devtools/check_distribution.py` fails an sdist that ships `images/`.
- By hand, once: the rendered README on a branch, on desktop and mobile web in both
  themes, and the link after the first release.

## Rollout Plan

Phase 1 lands with no user-visible change.
Phase 2’s tooling lands next; the README keeps its screenshot until the next app
release’s preparation records the first video, so main never links a release asset that
does not exist yet. If the attach step fails, the draft is fixed or deleted and nothing
is public.

## Open Questions

1. **WebP or GIF.** The plan picks an animated WebP (6.3 MB at 1200 px, 50 fps) over the
   toolkit’s GIF (15.4 MB at the same size and rate), pending the check that GitHub
   shows it. fdu ships a GIF. Is a WebP acceptable?
2. **Which release carries it.** The plan attaches the video to the macOS app’s release,
   which is already built on a Mac and drafted before publication.
   Would you rather it ride on the CLI’s release, which would then go tag, draft,
   publish, and need a Mac for each release that re-records?
3. **Where the click goes.** A tagged release asset downloads rather than plays.
   Should each recording also be uploaded once as a GitHub attachment, which plays in
   the browser, and the README link to that instead?
   It is a manual browser upload each time.
4. **When to re-record.** The plan re-records only in an app release that changes what
   the video shows, to limit clone growth (about 6.3 MB each).
   Would you rather re-record every app release?
5. **A failing take at release time.** The plan keeps the previous recording and files
   beads rather than blocking the release.
   Should a failing take block it instead?
6. **The Markdown chapter.** Which document should the quick scenario open instead of
   the README?
7. **The toolkit’s home.** `devtools/gui-demo/`, or leave it in `explorations/` with its
   status raised?
8. **Pull request #989’s README screenshot.** Commit `7ab670902` replaces the README’s
   image with a framed still of the macOS app’s home (`images/screenshot-home.png`, 2.1
   MB). With the demo leading the README, should that commit leave #989, or the still
   move to another page such as [the macOS app guide](../../../macos-app.md)?
9. **A journey audit in CI.** Should CI’s Chrome tier run the quick scenario without a
   camera on every pull request, to catch a broken selector before release time?

## References

- fdu: `docs/project/guides/release-process.md` (“Attach the demo video”, “The Demo
  Video”), `scripts/release/maintainer.py`, `tests/release/test_maintainer.py`,
  `tests/release/test_announce.py`, and commits `f5b5ac4b`, `2a643cfd`, `4ef6f94f`,
  `a0f8796f`.
- The GUI demo toolkit, `explorations/gui-demo/README.md` on pull request #989 (“Run
  It”, “Review a Take”, “Native Findings”), and the research brief,
  `docs/project/research/research-2026-11-29-gui-demo-videos.md` on pull request #979.
  Neither is on `main` yet.
- [Publishing](../../../publishing.md), the app release runbook in
  [the macOS app README](../../../../apps/macos/README.md), and the
  [macOS publishing plan](plan-2026-11-16-macos-app-publishing.md).
- [Supply-chain security](../../../../SUPPLY-CHAIN-SECURITY.md).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
