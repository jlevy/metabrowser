# Plan: vidtk, a Video Toolkit for Software Demos

**Date:** 2026-12-01

**Status:** Draft

## Overview

**vidtk** (video toolkit) makes demo videos of software from scripts: command-line and
terminal programs, web GUIs, and native macOS app windows.
A scenario file says what to do: the commands to run, the clicks, the keys, and the text
to type. vidtk performs it for real, films it frame-exactly, and renders a lossless
master, a web MP4, and the animated image a README embeds.
A `verify` command proves the video shows what happened, with nothing loading, missing,
or leaking. vidtk then publishes the result to a GitHub release, so a repository never
stores the media.

vidtk is an open-source (MIT) TypeScript package in its own repository, `jlevy/vidtk`.
It is published to npm as `vidtk` and runs with no install through `npx vidtk`. It ships
an agent skill, so a coding agent can make, check, and publish a demo end to end.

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
- Every part of it reaches a user through npm in one consistent way.
  `npx vidtk@<version> <command>` works on a machine with only Node and the system tools
  `vidtk doctor` names, and so does a pinned dev dependency.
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
- A GIF served with those headers plays inside `<img>` in Chromium (tested).
  For WebP, Chromium’s, Gecko’s, and WebKit’s image decoders choose the format from the
  bytes, so it should play the same way; that is still to test, with Safari and Firefox.
- A `<video>` that points at a release asset is removed, and GitHub never autoplays
  video, so the MP4 is a link.
- GitHub keeps `<picture>` with a `type="image/webp"` source and a GIF `<img>`. Every
  current browser plays animated WebP, and the GIF covers the rest.
- Most popular projects still embed a GIF, often 2–11 MB; animated WebP is rare but
  works. A draft release’s assets are not public, so a declaration names assets only on a
  published release.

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
5. **Publish** attaches the deliveries to a release, reads them back, and writes the
   declaration and the README embed.

`vidtk make` runs setup through verify; `publish` is separate because it changes a
release.

### Command Surface

| Command | Does |
| --- | --- |
| `vidtk doctor` | Checks Node, ffmpeg, Chrome, asciinema, Swift, and fonts, and prints how to install what is missing |
| `vidtk make <scenario>` | Setup, take, render, and verify, with deliveries written only on a pass |
| `vidtk take` / `render` / `verify` / `deliver` | Each stage alone, for review and reruns |
| `vidtk serve <take>` | The stage in play mode, to scrub a take |
| `vidtk publish --release <tag>` | Attach the deliveries to a release and write the declaration |
| `vidtk check [--release]` | The README and declaration check, offline or against the release |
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
│   ├── publish/       release attachment, declaration, README check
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
| `gh` (publishing only) | System, signed in by the user | System |

The user cache directory is `$XDG_CACHE_HOME/vidtk` or `~/Library/Caches/vidtk`. vidtk
never writes into its own package, so it runs the same from an `npx` cache, a global
install, or a project’s `node_modules`.

Three ways to run it, all from npm:

- **Zero install:** `npx vidtk@<version> make demo.md`. Pin a version: an unpinned `npx`
  fetches whatever is newest.
- **Pinned in a project:** a dev dependency, recorded in the project’s lockfile, run as
  `npx vidtk` or from a `package.json` script.
  fdu and Metabrowser use this, under their supply-chain rules.
- **Installed:** `npm install -g vidtk`.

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
  pinned `npx vidtk@<version>` fallback and leaves the permission to the agent’s user.

### Release Publishing

`publish` and `check` replace fdu’s `attach_demo` and `demo_check` and #1012’s
`devtools/demo_video.py`:

- `publish --release <tag>` attaches the README images and the MP4 to the release with
  `gh release upload`, never with `--clobber`. It reads them back, checks size and
  SHA-256, and only then writes the declaration and the README embed.
  It refuses a same-named asset with other bytes, and skips one with identical bytes.
- The README embed is a `<picture>`: an animated WebP source and a GIF `<img>` as its
  fallback, both from the tagged release, wrapped in a link to the release’s MP4.
- `check` runs offline in each repository’s lint: the declaration is well formed, the
  README embeds the declared images and links the declared MP4 by tagged URL, and no
  demo media is tracked in Git.
  Embeds in comments or code fences don’t count.
- `check --release` runs online: the release is published, and every declared asset is
  uploaded with the declared size and digest.

Which release carries a demo stays each repository’s choice.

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

- [ ] Add `publish`, `check`, and `check --release`, from #1012’s logic and fdu’s
  `attach_demo` and `demo_check`, with their tests.
- [ ] Test a WebP and a GIF served from a release in Chromium, Safari, and Firefox.
- [ ] Metabrowser’s Make targets call them, and `devtools/demo_video.py` goes.
- [ ] fdu’s release flow calls them, and its README embeds its demo from its release in
  place of `docs/media/fdu-demo.gif`.

## Testing Strategy

- **Unit tests** move with their code from both sources.
  The typing, pointer, and cadence tests pin their seeded outputs, so a port that
  changes a draw fails.
- **Same frames:** a recorded terminal take and a recorded GUI take are fixtures, and
  the extracted toolkit’s composite frame hashes must match the old toolkit’s.
- **Zero install:** CI packs the package (`npm pack`) and runs
  `npx ./vidtk-<version>.tgz` for `doctor` and a terminal `make`, with an empty `HOME`
  and a read-only package directory, which proves nothing writes into the package.
- **Backends in CI:** Linux and macOS runners run the terminal end-to-end test with
  asciinema, ffmpeg, and Chrome; the Chrome backend films a static example page; the
  macOS runner builds the Swift host and drives a static page.
  Filming a real app stays local.
- **Publishing:** `check` runs on fixtures offline; `publish` and `check --release` run
  against a fake `gh` that records its calls, and once against a real release by hand.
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
