# Plan: vidtk, a Video Toolkit for Software Demos

**Date:** 2026-12-01

**Status:** Metabrowser’s CLI and native capture paths use the vidtk preview through the
adapter landed in #1016 and updated in #1035 and #1038. A published toolkit release,
shared hosting checks, and the remaining consumer migration stay in progress.

## Overview

**vidtk** (video toolkit) makes demo videos of software from scripts: command-line and
terminal programs, web GUIs, and native macOS app windows.
A scenario file says what to do: the commands to run, the clicks, the keys, and the text
to type. vidtk performs it for real, films it frame-exactly, and renders a lossless
master and every format the target channels need: web video, animated images, and
stills. A `verify` command proves the video shows what happened, with nothing loading,
missing, or leaking.
vidtk then prepares the result for any host, a GitHub release among them, so a
repository never stores the media.

Its use cases are making a demo in all the formats relevant to each channel (a GitHub
README, a docs site, npm and PyPI pages, a product page, social posts, chat, release
notes, slides), and giving agents a tool they can use in any other situation that calls
for video documenting a terminal or GUI application.
GitHub is one channel, not the center of the design.

vidtk is an open-source (MIT) TypeScript package in its own repository, `jlevy/vidtk`.
Its npm package is named `vidtk-cli`. After release, run a specific version without a
project install using `npx vidtk-cli@<version>`. It ships an agent skill, so a coding
agent can make, check, and host a demo end to end.

It replaces two toolkits that grew separately and share much of their design:

- fdu’s
  [`packages/cli-animate`](https://github.com/jlevy/fdu/tree/main/packages/cli-animate)
  films terminal sessions: it records a scripted session with asciinema, replays the
  cast in an xterm.js page, and captures it into a lossless master.
- Metabrowser’s [`explorations/gui-demo`](../../../../explorations/gui-demo/README.md)
  films the app’s GUI, in headless Chrome or in a native macOS window.
  It ported cli-animate’s profiles, typing model, frame arithmetic, capture, and seek
  contract, and each borrowed file names its source.

It also replaces both repositories’ release paths for their demos: fdu’s
`scripts/release/maintainer.py` steps, and Metabrowser’s draft
[#1012](https://github.com/jlevy/metabrowser/pull/1012). Metabrowser’s README plan,
[#1011](https://github.com/jlevy/metabrowser/pull/1011), uses that path until vidtk
replaces it.

## Goals

- One toolkit makes demos of CLI programs, web GUIs, and native macOS app windows, with
  one core (driving, capture, delivery, verification, receipts, and publishing) and a
  backend for each kind of target.
- Delivery is by named channel profiles, each a documented starting point of typical
  values with every value overridable; `github-readme` is one of them.
- vidtk calls no host’s API. Its guides give each channel’s hosting and embedding steps,
  such as the exact `gh` commands and their requirements for GitHub, and the skill
  points an agent at them.
- Every part of it reaches a user through npm in one consistent way.
  `npx vidtk-cli@<version> <command>` works on a machine with only Node and the system
  tools `vidtk doctor` names, and so does a pinned dev dependency.
  Nothing it needs at run time is written into its own install directory.
- An agent learns it from one portable skill, which the package ships and installs at
  project or user scope.
- fdu and Metabrowser each consume a released version and delete their own copies.
- Neither repository stores demo media in Git.
  The README’s animated image and the MP4 are release assets, and the tree holds only a
  small declaration of them.
- Every existing demo still passes its own `verify` after the move, and the extracted
  toolkit renders today’s takes to the same composite frames.

## Non-Goals

- Filming another program’s windows.
  The macOS backend films only the window of its own host process.
  Another app’s windows would need the Screen Recording grant and accessibility-driven
  or posted input, which is new work.
- Native macOS UI that is not a WebKit view (AppKit or SwiftUI controls), and Windows or
  Linux GUI capture.
- A hosted service or a visual editor.
- Changing what any existing demo shows.
- Removing media already in fdu’s history.

## Background

### What the Two Sources Share

| Concern | cli-animate (fdu) | gui-demo (Metabrowser) |
| --- | --- | --- |
| Delivery profiles: lossless master, web MP4, GIF | `src/profiles.ts` | `core/profiles.mjs`, ported |
| Seeded typing model | `src/typing.ts` | `core/typing.mjs`, ported |
| Seek-contract capture with frame reuse | `src/render.ts`, `stage/stage.html` | `render.mjs`, `stage/stage.js`, ported |
| Frame check against an event timeline | `src/verify.ts` | `core/frames.mjs`, ported, plus eight more checks |
| One receipt per delivery | `<video>.json` | `<video>.json`, the same shape |
| Strict scenario schema | zod, YAML | zod, Markdown front matter, generated JSON Schema |
| Release attachment and declaration | `maintainer.py` `attach_demo`, `demo_check` | #1012’s `devtools/demo_video.py` |

They differ in four ways:

- **Driving Chrome.** cli-animate uses `playwright-core`. gui-demo speaks the DevTools
  Protocol directly (`backends/chrome/browser.mjs`), as Metabrowser’s policy requires.
- **What `verify` checks.** cli-animate checks frames only.
  gui-demo also checks waits, input delivery, holds, loading states, the cursor,
  captions, hygiene (visible text against deny rules), and delivery stream tags.
- **Provenance.** cli-animate’s receipts record no commit, store an absolute scenario
  path, and its commands inherit the full parent environment.
  gui-demo’s take receipt records the corpus commit but not the dirty state or digests
  of its inputs.
- **Packaging.** cli-animate is `private` in fdu’s npm workspace and writes its fonts
  into its own `stage/fonts/`, which would fail inside a read-only `npx` cache.
  gui-demo is not packaged at all.

The research brief compared ways to share this code and chose to borrow first and
consolidate once a second backend existed
([Code Sharing with fdu’s cli-animate](../../research/research-2026-11-29-gui-demo-videos.md#code-sharing-with-fdus-cli-animate)).
gui-demo now has two backends, so the seams between core and backend are known.

### Hosting and Format Facts

These were checked on 2026-12-01 and set the publishing design:

- A release asset URL,
  `https://github.com/<owner>/<repo>/releases/download/<tag>/<file>`, redirects to
  `release-assets.githubusercontent.com`, which serves every asset as
  `application/octet-stream` with `content-disposition: attachment`.
- GitHub’s Markdown render leaves `github.com` image URLs unproxied, so camo’s 5 MiB
  limit on proxied images does not apply.
  github.com’s content security policy allows that host for images but not for media.
- An animated WebP and a GIF served with those headers both play inside `<img>` in
  Chromium, in WebKit (a `WKWebView` on macOS 26), and in Firefox 160. This was tested
  with the demo uploaded to Metabrowser’s `v0.15.0` release.
- npm renders READMEs with GitHub’s pipeline, which leaves `github.com` URLs unproxied,
  and its image policy allows any host, so release assets load there too.
  PyPI proxies every README image through pypi-camo, a fork of go-camo
  ([pypi/camo](https://github.com/pypi/camo), `pkg/camo/proxy.go`), which answers 400 to
  any response whose type is not `image/*`. So a release-asset image is broken on PyPI:
  read from the source, not tested live.
- A `<video>` that points at a release asset is removed, and GitHub never autoplays
  video, so the MP4 is a link.
- GitHub keeps `<picture>`, `<source type>`, and `<source media>` with
  `prefers-color-scheme` and `prefers-reduced-motion`. It strips `srcset` descriptors,
  `sizes`, `loading`, and `style`, and turns `height` into `max-height`.
- GitHub adds its play and pause control only to a bare GIF `<img>`, never to WebP or to
  an image inside `<picture>`.
- Outside a repository page, as on npm, GitHub’s render wraps an `<img>` in a link.
  An `<a>` around a `<picture>` then moves the `<img>` out of it, which orphans the WebP
  source, so the embed never sits inside a link.
- PyPI keeps `<picture>` but strips `<source>`, so it always shows the `<img>`.
- A draft release’s assets are not public, so a declaration names assets only on a
  published release.
- Files attached through the web editor or `gh … --attach` (gh 2.99 and later) are
  served from `github.com/user-attachments/assets/<id>` with their real `image/*` type,
  so they pass pypi-camo.
  Images are capped at 10 MB, video at 10 MB on Free plans and 100 MB on paid plans.
  They take no repository space but belong to an issue or comment, not to a version.

What other projects do, from a survey of 37 notable repositories’ READMEs on 2026-12-01:
- **GIF still dominates:** it leads 16 of the 20 animated demos.
  One uses WebP (atuin, with dark and light variants), one uses an attached MP4
  (lazygit), and two use animated SVG.
- **15 of the 37 lead with a static screenshot**, including ripgrep, bat, fzf, helix,
  codex and Warp.
- **Animated demos range from 103 KB to 11 MB**, with a median of about 1.35 MB; only
  three exceed 5 MB. Most run 6–20 s at 10–25 fps, and charm’s run at 50 fps.
- **Nobody hosts demos on release assets** or offers a reduced-motion still.
- **The README column on a github.com repository page is 838 CSS px wide** at viewports
  of 1440 px and wider, 823 at 1280, and 294–364 on phones.
  `width` is honored, and `max-width: 100%` shrinks the image on narrow screens.

## Design

### What vidtk Films

| Target | Backend | How it drives | Camera |
| --- | --- | --- | --- |
| CLI and TUI programs | `terminal` | asciinema’s headless PTY; a seeded prompt types each command, with OSC step markers | The cast replayed in an xterm.js stage |
| Web GUIs | `chrome` | DevTools Protocol input events in headless Chrome | Screencast, or virtual-time screenshots |
| macOS app windows built on WebKit | `macos` | In-process `NSEvent`s from a Swift host, with no real pointer | ScreenCaptureKit filming the host’s own window, title bar included; `WKWebView.takeSnapshot` as a slower fallback |

The macOS host needs no permission grant: `SCShareableContent.currentProcess` offers a
process its own windows without asking, and its input never leaves the process.
Every backend writes the same take record, an event track of steps, inputs, waits, and
frames, and everything after the take is shared.

### Pipeline

1. **Setup** runs a scenario’s hidden preparation, such as building demo data or
   starting a server, and checks that every target the scenario names exists.
2. **Take** drives the target and writes the take record and its frames.
3. **Render** composes the stage (window, cursor, optional overlays), captures a
   lossless master by seeking frame by frame, and derives each delivery from it: web
   MP4, GIF, and animated WebP.
4. **Verify** runs every check against the take and the master, and refuses delivery
   when one fails.
5. **Prepare** names the deliveries by content, writes their manifest and the README
   embed, and prints the commands that host them.

`vidtk make` runs setup through verify; hosting is separate because it changes a
release, and the repository runs it.

### Command Surface

| Command | Does |
| --- | --- |
| `vidtk doctor` | Checks Node, ffmpeg, Chrome, asciinema, Swift, and fonts, and prints how to install what is missing |
| `vidtk make <scenario>` | Setup, take, render, and verify, with deliveries written only on a pass |
| `vidtk take` / `render` / `verify` / `deliver` | Each stage alone, for review and reruns |
| `vidtk serve <take>` | The stage in play mode, to scrub a take |
| `vidtk prepare` | Name the deliveries by content, write the manifest, and print the `gh` commands that host them |
| `vidtk embed --base-url <url>` | Render the README embed for a host |
| `vidtk check [--base-url <url>]` | The README and manifest check, offline or over HTTP against the host |
| `vidtk guide github` | Print the GitHub hosting guide: `gh` commands, versions, and sign-in |
| `vidtk schema` | Print the scenario JSON Schema |
| `vidtk fonts` | Fetch the hash-pinned stage fonts into the cache |
| `vidtk skill [install]` | Print the agent skill, or install it at project or user scope |

Every command keeps cli-animate’s conventions: `--json`, `--quiet`, `--verbose`, and
`--color`; results on standard output and progress on standard error; exit 0 for
success, 1 for a failed check, and 2 for a usage or environment error.

### Repository Layout and Conventions

`jlevy/vidtk` is a single published TypeScript package, set up as tbd’s guidelines
prescribe: `typescript-rules`, `typescript-cli-tool-rules`,
`typescript-lint-format-rules`, `typescript-code-coverage`,
`typescript-yaml-handling-rules`, `golden-testing-guidelines`, `ci-and-gates-rules`,
`release-engineering-rules`, `supply-chain-hardening`, and `cli-agent-skill-patterns`.
It is tracked with tbd beads, is MIT licensed, and starts from cli-animate’s history.

```text
vidtk/
├── src/
│   ├── core/          track, receipts, typing, pointer, cadence, profiles, frames, hygiene
│   ├── scenario/      the envelope and each backend's step schema (zod is the source)
│   ├── backends/
│   │   ├── terminal/  asciinema recording, the prompt driver, cast handling
│   │   ├── chrome/    DevTools session, driver, cameras
│   │   └── macos/     host protocol client, window and snapshot cameras
│   ├── render/        stage server, capture, delivery
│   ├── verify/        the checks
│   ├── publish/       content-addressed sets, manifest, embed, README check
│   └── cli/           commands and output
├── stage/             the compositor pages: terminal and GUI stages
├── macos-host/        the generic Swift WebKit host, built on first use
├── schemas/           the generated scenario JSON Schema
├── skill/             SKILL.md and its references
├── examples/          small scenarios for each backend, used by the end-to-end tests
├── tests/
└── docs/
```

### Where Each Source File Goes

| Source | Goes to |
| --- | --- |
| cli-animate `src/*`, `stage/stage.html`, `skill/`, docs | `vidtk` `src/`, `stage/`, `skill/`, `docs/`, with history |
| cli-animate `examples/fdu/*`, `commit-mtimes.py` and its test | Back to fdu, as its demo adapter |
| gui-demo `core/*` | `src/core/` and `src/scenario/`, ported to TypeScript and folded into their cli-animate sources |
| gui-demo `backends/chrome/*`, `backends/macos/*` | `src/backends/chrome/`, `src/backends/macos/` |
| gui-demo `render.mjs`, `verify.mjs`, `take.mjs`, `setup.mjs`, `make.mjs`, `lifecycle.mjs` | `src/render/`, `src/verify/`, and `src/cli/` |
| gui-demo `stage/*` | `stage/`, as the GUI stage beside the terminal stage |
| gui-demo `tests/*` | `tests/`, with their code |
| The drive protocol and window capture in Metabrowser’s `apps/macos/webkit-gate/driver/Drive.swift` | `macos-host/`, as a generic host; Metabrowser’s WebKit gate keeps its own host |
| #1012 `devtools/demo_video.py` | `src/publish/`, rewritten in TypeScript |
| gui-demo `corpus.mjs`, `profile_metab.py`, `scenarios/`, `targets.yaml`, experiments | Stay in Metabrowser as its adapter and research record |

### The macOS Host Protocol

The macOS backend talks to its host over one JSON line per command and reply.
The commands are those Metabrowser’s host answers today: `navigate`, `addScript`,
`eval`, `mouse`, `wheel`, `key`, `screenshot`, `state`, `capture` and `stopCapture` for
the window camera, and `film` and `stopFilm`. `backends/macos/host.mjs` translates the
DevTools calls the shared driver makes into these, so one driver serves the Chrome and
macOS backends. vidtk ships a generic host that loads any URL in a WebKit view.
An app whose demo needs its own web view class and configuration supplies a host that
speaks the same protocol, as Metabrowser does.

### Scenarios

One envelope serves every backend:

- shared fields: `title`, `video` (backend, camera, frame, overlays, output), `typing`,
  `captions`, `hygiene`, lead-in, and tail
- a step schema for each backend: `run` and `comment` for the terminal; `wait`, `hover`,
  `click`, `type`, `key`, and `hold` for GUIs
- a YAML file, or Markdown with YAML front matter.
  The zod model is the source, its JSON Schema is generated into `schemas/`, and
  `vidtk schema` prints it

### Distribution Through npm

Every part of vidtk reaches the user in one of three ways: inside the npm package, as an
npm dependency, or fetched into vidtk’s cache on first use.
Only the system tools `vidtk doctor` checks come from elsewhere.

| Element | How it arrives | Where it lives at run time |
| --- | --- | --- |
| CLI and core (compiled JavaScript) | The package | The package, read-only |
| Stage pages, scenario JSON Schema, skill | The package | The package, read-only |
| xterm.js, zod, yaml, command-line parsing | npm dependencies | `node_modules`, pinned by the consumer’s lockfile |
| Stage fonts | `vidtk fonts`, or on first render; pinned by SHA-256 | The user cache directory |
| Swift macOS host | Its source ships in the package; built with `swift build` on first use, keyed by vidtk’s version and the source’s digest | The user cache directory |
| Chrome | The system’s Chrome, or `CHROME_PATH` | System |
| ffmpeg and ffprobe | System | System |
| asciinema 3.x (terminal backend only) | System | System |
| Swift toolchain (macOS backend only) | Xcode Command Line Tools | System |
| `gh` (optional, GitHub hosting only; vidtk never runs it) | System, signed in by the user | System |

The user cache directory is `$XDG_CACHE_HOME/vidtk` or `~/Library/Caches/vidtk`. vidtk
never writes into its own package, so it runs the same from an `npx` cache, a global
install, or a project’s `node_modules`.

Once a version is published, it can be run three ways:

- Run `npx vidtk-cli@<version> make demo.md` without a project install.
- Add `vidtk-cli` at an exact version as a dev dependency and record it in the project’s
  lockfile. Run the `vidtk` executable from a `package.json` script.
- Install it globally with `npm install -g vidtk-cli@<version>` and run `vidtk`.

Until they adopt an npm release, fdu and Metabrowser pin the toolkit as a Git submodule
under their supply-chain rules.

Releases are published from `jlevy/vidtk` by a GitHub Actions workflow on each `v*` tag.
It runs `npm publish --provenance --access public` through npm trusted publishing
(OIDC), so no long-lived npm token exists.

### Agent Skill

vidtk is a self-installing CLI (L2 in `cli-agent-skill-patterns`):

- `skill/SKILL.md` is one portable skill in the Agent Skills format.
  Its description names the activation terms: demo video, README GIF, screencast,
  terminal recording, and app walkthrough.
  It points to `vidtk --help` and to references for each backend rather than restating
  them.
- `vidtk skill` prints it; `vidtk skill install --project` writes the bundle to the
  project’s agent skills directory, and `--user` to the user’s. An install replaces only
  its own bundle.
- The skill never pre-approves a general runner such as `Bash(npx:*)`. It names the
  pinned `npx vidtk-cli@<version>` fallback and leaves the permission to the agent’s
  user.

### Release Publishing

vidtk prepares, embeds, and checks deliveries, and leaves hosting to the repository.
It never calls `gh` or a GitHub API: it is a general toolkit, and a dependency on one
host would make every other host second class.
Instead its guide gives the exact `gh` commands, and their requirements, for hosting on
GitHub, and the skill points there.
`prepare` and `check` replace the logic in fdu’s `attach_demo` and `demo_check` and
#1012’s `devtools/demo_video.py`; each repository’s Make targets run the `gh` steps.

- `prepare` writes a delivery set: the WebP, the GIF, the still PNG, and the MP4, each
  named by a prefix of its SHA-256, and a manifest of names, sizes, and digests.
  Identical bytes give identical names, so uploading again is a no-op, and no name is
  ever overwritten in place.
  It prints the `gh` commands that host the set on a given tag, as text to run.

- `embed --base-url <url>` renders the README embed for any host.
  It is a `<picture>`:
  - a reduced-motion source naming the still PNG;
  - an animated WebP source;
  - an `<img>` fallback.

  It is not wrapped in a link (see the facts above).
  A line under it links the MP4.
  [Delivering to a GitHub README](#delivering-to-a-github-readme) sets the defaults.

- `check` runs offline in each repository’s lint: the manifest is well formed, the
  README embeds one complete set, and no demo media is tracked in Git.
  Embeds in comments or code fences don’t count.

- `check --base-url <url>` runs online over plain HTTP: every file of the set the README
  references resolves with the manifest’s size and digest, all or none.
  It also lists sets on the manifest that no README references, for pruning.

- `doctor` lists dependencies by purpose: ffmpeg and each backend’s needs are required,
  and `gh` is optional, reported with its version and sign-in state.

#### Iterating on a Release’s Demo

A release’s demo can be remade any number of times, because GitHub release assets are
added and deleted independently of the release and of each other.
The loop, which vidtk’s guide documents with exact commands:

1. Remake the take and `prepare` a new set.
2. Upload every file of it: `gh release upload <tag> <files…>`, never `--clobber`.
3. `check --base-url` the new set.
4. Commit the README change to the new embed.
5. Later, delete sets no README references: `gh release delete-asset <tag> <name>`.

A reader sees the whole old set or the whole new set, never a mix or a missing image.
The guide also covers:
- user-attachments through `gh issue comment --attach`, which needs gh 2.99 or later,
  for a README that is also a PyPI long description;
- immutable releases, which refuse new assets after publishing, so such a repository
  keeps its demos on a separate mutable release;
- the sign-in scope `gh auth status` must show.

Which release carries a demo stays each repository’s choice.

### Delivering to a GitHub README

Every value below is settable by a flag or in the scenario, and these are the defaults.
vidtk’s encoding guide documents each one, with a typical range, a heuristic for
choosing it, and measurements.

The measurements all come from one demo: a framed macOS window, 25.8 s long, 1200 px
wide at 1×, a `libwebp_anim` encode, with duplicate frames dropped (`mpdecimate`,
variable frame durations).

| Frames per second | Quality | Width | Size |
| --- | --- | --- | --- |
| 25 | q80 | 1200 | 4.0 MB |
| 50 | q80 | 1200 | 6.0 MB |
| 50 | q90 | 1200 | 8.1 MB |
| 50 | q80 | 1600 | 8.8 MB |

Dropping duplicate frames saved only 3%, because `libwebp_anim` already merges identical
frames, and it made the 50 fps GIF slightly larger (15.8 MB against 15.4 MB).

| Setting | Default | Why |
| --- | --- | --- |
| Primary image | Animated WebP, q80 | At the same frame rate it is about 40% of the GIF’s size. q80 and q90 showed UI text without visible fringing. |
| Fallback `<img>` | GIF at 1× and 25 fps, or the still when the GIF is over budget | github.com never downloads the fallback. npm and PyPI always show it, so it is what package-page readers see. |
| Reduced motion | `<source media="(prefers-reduced-motion: reduce)">` naming a still PNG, first | GitHub’s own pause control never reaches WebP or `<picture>`. |
| Frame rate | 25 fps; 50 for scroll- or animation-heavy UI | 25 fps costs two thirds of 50. Most surveyed loops run 10–25 fps. |
| Width | 1200 px source shown with `width="800"`; 1600 px for loops of about 12 s or less | The README column is 838 px wide, so 1200 px is about 1.5× on a desktop and over 3× on a phone. |
| Length | 6–20 s | It keeps the image within budget at 25 fps. |
| Size budget | Warn over 5 MiB, target 3 MB | The surveyed median is about 1.35 MB. 5 MiB is camo’s limit on proxied images. `verify` names which setting to lower first: frame rate, then width, then length. |
| Host | A tagged release, or attachments when the README is also published to PyPI | A release ties the media to a version and takes no repository space. Only attachments pass pypi-camo. |
| Dark and light | Off; a `prefers-color-scheme` source pair when the app has both themes | Each theme doubles the media. |
| MP4 | 2× and 60 fps, CRF 16, linked under the image | It is for readers who want full resolution. GitHub never plays video inline. |

When one frame shows the value, as with search output or a diff, use a still screenshot.
When the walkthrough runs over about 30 s, link the MP4 or an attached video.

### API Changes

None in either product.
fdu’s demo Make targets and CI step, and Metabrowser’s `make demo` and
`make demo-check`, call `vidtk` in place of their own copies.

## Implementation Plan

Each phase is one stack of pull requests in `jlevy/vidtk`, plus the pull request in the
consumer repository that adopts it.

### Phase 1: vidtk Repository, Terminal Backend, npm Distribution

- [ ] Create `jlevy/vidtk` (MIT) from `packages/cli-animate` with its history
  (`git filter-repo --subdirectory-filter`). Set it up as the tbd TypeScript guidelines
  above prescribe, with tbd for beads.
- [ ] Restructure into the layout above, with the terminal pipeline in
  `src/backends/terminal/`.
- [ ] Replace `playwright-core` with a DevTools Protocol session ported from gui-demo’s
  `backends/chrome/browser.mjs`. This is the one change to cli-animate’s pipeline, and
  the same-frames test below guards it.
- [ ] Move fonts to the cache directory, and audit every write so nothing lands in the
  package.
- [ ] Add provenance to receipts (commit, dirty state, digests), store paths relative to
  the scenario, and run commands with an allowlisted environment.
- [ ] Make the typing model’s calibration text generic, and move the fdu examples and
  `commit-mtimes.py` back to fdu.
- [ ] Ship the skill with `vidtk skill install`.
- [ ] Add CI, the trusted-publishing workflow, and the first release.
- [ ] fdu depends on the release, deletes `packages/cli-animate`, and remakes its demo.

### Phase 2: GUI Backends

- [ ] Port gui-demo’s core to TypeScript, folding each borrowed file back into its
  source: track, composition, overlays, pointer, cadence, the verify checks, and the
  scenario envelope. Keep the 50 fps GIF profile, and add the WebP profile.
- [ ] Add the Chrome backend, and the macOS backend with the host protocol, both
  cameras, and the generic Swift host built on first use.
- [ ] Release it. Metabrowser depends on the release, keeps its adapter (scenarios,
  targets, corpus, `profile_metab.py`, and its own host behind the protocol), deletes
  the toolkit code from `explorations/gui-demo`, and remakes its demo on both backends.

### Phase 3: Release Publishing

- [ ] Add `prepare`, `embed`, `check`, and `check --base-url`, from #1012’s logic and
  fdu’s `attach_demo` and `demo_check`, with their tests, and no GitHub calls.
- [ ] Write the GitHub hosting guide with exact `gh` commands and requirements, and
  point the skill and `doctor` at it.
- [x] Test a WebP and a GIF served from a release in Chromium, WebKit, and Firefox.
- [ ] Test that user-attachment URLs pass pypi-camo on a real PyPI page, and record the
  result in the guide.
- [ ] Metabrowser’s Make targets run the iterate loop through `vendor/vidtk` and `gh`,
  and `devtools/demo_video.py` goes.
- [ ] fdu’s release flow calls them, and its README embeds its demo from its release in
  place of `docs/media/fdu-demo.gif`.

## Testing Strategy

- **Unit tests** move with their code from both sources.
  The typing, pointer, and cadence tests pin their seeded outputs, so a port that
  changes a draw fails.
- **Same frames:** a recorded terminal take and a recorded GUI take are fixtures, and
  the extracted toolkit’s composite frame hashes must match the old toolkit’s.
- **Zero install:** CI packs the package (`npm pack`) and runs
  `npx ./vidtk-cli-<version>.tgz` for `doctor` and a terminal `make`, with an empty
  `HOME` and a read-only package directory, which proves nothing writes into the
  package.
- **Backends in CI:** Linux and macOS runners run the terminal end-to-end test with
  asciinema, ffmpeg, and Chrome; the Chrome backend films a static example page; the
  macOS runner builds the Swift host and drives a static page.
  Filming a real app stays local.
- **Publishing:** `check` runs on fixtures offline, and `check --base-url` against a
  local HTTP fixture; the guide’s `gh` loop runs once against a scratch release.
- **Consumers:** each repository makes and verifies its demo on the new release before
  deleting its old copy.

## Rollout Plan

- Each consumer admits vidtk under its own first-party rule.
  Metabrowser adds a reviewed row for each adopted release, as
  [SUPPLY-CHAIN-SECURITY.md](../../../../SUPPLY-CHAIN-SECURITY.md#audited-first-party-exceptions)
  describes. fdu exempts first-party tools by identity, as its own supply-chain document
  does.
- Each phase ends with a consumer on a released version and its old copy deleted, so
  there is never a period with two maintained copies.

## Open Questions

1. **One scenario envelope.** One schema with a step schema per backend (the plan), or
   the terminal’s YAML and the GUI’s Markdown front matter as separate formats?
2. **The generic macOS host.** Ship a generic Swift host (the plan), or support only
   app-supplied hosts?
3. **fdu’s GIF.** Move fdu’s README image to its release (the plan), or keep its current
   layout?
4. **cli-animate’s history.** Carry it into `jlevy/vidtk` (the plan), or start fresh
   with a pointer to fdu?
5. **Order.** Should Phase 3 come before Phase 2, so both repositories stop adding media
   to Git sooner?
6. **Fonts.** Fetch the stage fonts on first use (the plan), or bundle them in the
   package if their licence allows it, which removes the only first-run download?
7. **Metabrowser’s README host.** Decided 2026-12-02: a dedicated, mutable `demos`
   release on `jlevy/metabrowser`, so the demo can be remade by the iterate loop above
   without touching a version’s release.
   How the README reads as a PyPI long description, where release-asset images are
   broken, stays open in Metabrowser’s README plan.
8. **Metabrowser’s demo length and frame rate.** Decided 2026-12-02: the highest
   reasonable frame rate, a 60 fps WebP at quality 90 (9.5 MB for the 25.8 s take), set
   in its scenario; vidtk’s `github-readme` default stays 25 fps at quality 80.

## References

- [GUI demo toolkit README](../../../../explorations/gui-demo/README.md) and its
  [Borrowed Files](../../../../explorations/gui-demo/README.md#borrowed-files)
- [Research: Scripted Demo Videos of the Metabrowser GUI](../../research/research-2026-11-29-gui-demo-videos.md)
- The README demo plan and publish path:
  [#1011](https://github.com/jlevy/metabrowser/pull/1011) and
  [#1012](https://github.com/jlevy/metabrowser/pull/1012)
- fdu’s [cli-animate](https://github.com/jlevy/fdu/tree/main/packages/cli-animate), its
  plan `packages/cli-animate/docs/project/specs/active/plan-2026-10-04-cli-animate.md`,
  and its release guide `docs/project/guides/release-process.md`
- [Agent Skills specification](https://agentskills.io/specification)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
