# Plan: One Demo Toolkit for Terminal and GUI Demos

**Date:** 2026-12-01

**Status:** Draft

## Overview

Two repositories now make their README demos with two separate toolkits that share much
of their design.

- fdu’s
  [`packages/cli-animate`](https://github.com/jlevy/fdu/tree/main/packages/cli-animate)
  films terminal sessions.
  It records a scripted session with asciinema, replays the cast in an xterm.js page,
  and captures it frame by frame into a lossless master.
  It derives the web MP4 and the GIF from that master and checks the frames against the
  cast’s events.
- Metabrowser’s [`explorations/gui-demo`](../../../../explorations/gui-demo/README.md)
  films the app’s GUI, in headless Chrome or in a native macOS window.
  It ported cli-animate’s profiles, typing model, frame arithmetic, capture, and seek
  contract from TypeScript to JavaScript.
  Each borrowed file names its source, so the two copies can later be folded back
  together.

Each repository also has its own release path for the result.
fdu attaches the MP4 to its release from `scripts/release/maintainer.py` and commits the
GIF to `docs/media/`. Metabrowser’s draft
[#1012](https://github.com/jlevy/metabrowser/pull/1012) attaches both the GIF and the
MP4 to the macOS app’s release and commits only their declaration.

This plan moves both toolkits and both release paths into one standalone toolkit with a
terminal backend and GUI backends.
Each repository keeps only what is specific to it: its scenarios, its demo data, how its
app starts, and its hygiene rules.

## Goals

- One toolkit, in its own repository, makes terminal demos and GUI demos.
  It has one core (capture, delivery, verification, receipts, and release publishing)
  and a backend for each kind of target.
- fdu and Metabrowser each consume a released version of it and delete their own copies:
  cli-animate leaves fdu, and the toolkit code in `explorations/gui-demo` leaves
  Metabrowser.
- Neither repository stores demo media in Git.
  The README’s animated copy and the MP4 are release assets.
  The tree holds a small declaration (asset names, sizes, SHA-256 digests, and the
  release tag), and the README embeds the tagged asset by URL.
- One check, run offline in each repository’s lint, ties the README’s embed to the
  declaration. A second check, run online at release time, ties the declaration to the
  published release’s assets.
- Every demo keeps passing its own `verify` after the move, with the same checks it has
  today. The extracted toolkit renders today’s takes to the same composite frames.

## Non-Goals

- Filming arbitrary native macOS apps (AppKit or SwiftUI windows that are not a WebKit
  view). That needs a ScreenCaptureKit camera and accessibility-driven input, both of
  which are new work.
- Windows or Linux GUI capture.
- A hosted service, a GUI editor, or a format for third parties beyond the scenario
  files.
- Changing what any demo shows.
  The move keeps each scenario’s steps and each take’s frames.
- Removing the media already in fdu’s history.
  Only new recordings stay out of the tree.

## Background

### What the Two Toolkits Share

These parts are the same design in both, and partly the same code:

| Concern | cli-animate (fdu) | gui-demo (Metabrowser) |
| --- | --- | --- |
| Delivery profiles: lossless master, web MP4, GIF | `src/profiles.ts` | `core/profiles.mjs`, ported |
| Seeded typing model | `src/typing.ts` | `core/typing.mjs`, ported |
| Seek-contract capture with frame reuse | `src/render.ts`, `stage/stage.html` | `render.mjs`, `stage/stage.js`, ported |
| Frame check against an event timeline | `src/verify.ts` | `core/frames.mjs`, ported, plus eight more checks |
| One receipt per delivery | `<video>.json` | `<video>.json`, in the same shape |
| Scenario schema with strict validation | zod, YAML | zod, Markdown front matter, JSON Schema |
| Release attachment and declaration | `maintainer.py` `attach_demo`, `demo_check` | #1012’s `devtools/demo_video.py` |

They differ in these ways:

- **Driving Chrome.** cli-animate drives Chrome through `playwright-core`. Metabrowser
  drives Chrome over raw DevTools Protocol by policy, and gui-demo’s
  `backends/chrome/browser.mjs` already replaces the few Playwright calls a capture
  needs.
- **What `verify` checks.** cli-animate checks frames only.
  gui-demo also checks waits, input delivery, holds, loading states, the cursor,
  captions, hygiene (visible-text scanning against deny rules), and delivery stream
  tags.
- **Provenance.** Neither receipt records the commit, the dirty state, or input digests.
  cli-animate’s record receipt stores an absolute scenario path, and its commands
  inherit the full parent environment.
- **GIF rate.** gui-demo’s GIF profile is now 50 fps (2 cs delays); cli-animate’s is 25
  fps.

The research brief compared three ways to share this code and chose to borrow first and
consolidate once a second backend existed:
[Code Sharing with fdu’s cli-animate](../../research/research-2026-11-29-gui-demo-videos.md#code-sharing-with-fdus-cli-animate).
gui-demo now has two backends, Chrome and macOS, so the seams between core and backend
are known.

### Release Hosting Facts

These were verified on 2026-12-01 and set the hosting design:

- A release asset URL,
  `https://github.com/<owner>/<repo>/releases/download/<tag>/<file>`, redirects to
  `release-assets.githubusercontent.com`. That host serves every asset as
  `application/octet-stream` with `content-disposition: attachment`, whatever content
  type the upload recorded.
- GitHub’s Markdown render leaves `github.com` image URLs unproxied, and github.com’s
  content security policy lists that host under `img-src` but not `media-src`. Browsers
  sniff image bytes inside `<img>`, so a README can embed a GIF or WebP from a release;
  it can only link the MP4.
- A draft release’s assets are not public.
  The declaration names an asset only once its release is published.

## Design

### Approach

Start from cli-animate, which was laid out to be extracted, and grow it into the shared
toolkit in its own repository.
Fold gui-demo’s core and backends into it as TypeScript, since the borrowed files were
ported with JSDoc types so that folding them back is a diff.
Replace Playwright with gui-demo’s raw DevTools Protocol session, so the toolkit has one
Chrome transport and Metabrowser’s policy holds.

The toolkit is a Node command-line tool with the same conventions cli-animate has today:

- `--json`, `--quiet`, `--verbose`, and `--color` on every command
- exit 0 for success, 1 for a failed check, 2 for a usage or environment error
- `doctor` for prerequisites, `fonts` for hash-pinned fonts, and `skill` for the agent
  skill

### Components

**Core.** No knowledge of terminals or GUIs:

- the take record (an event track) and the receipts, which gain the commit, the dirty
  state, and digests of the scenario, the take, and the stage
- the seeded typing model, the pointer model, and the cadence rules
- the stage compositor and its seek contract, capture to a lossless master, and the
  delivery profiles: master, web MP4, GIF, and an animated WebP for READMEs
- `verify`’s framework, the frame check, the delivery check, and the hygiene check,
  which scans visible text against each repository’s deny rules
- release publishing (below)

**Backends.** Each one turns a scenario’s steps into an event track and frames:

- **Terminal:** asciinema’s headless PTY, the seeded prompt driver with its step
  markers, and the xterm.js stage.
  This is cli-animate’s pipeline unchanged.
- **Chrome:** the DevTools Protocol driver and its screencast and virtual-time cameras.
- **macOS window:** a small Swift host for a WebKit view, started on demand with
  `swift build`. Input reaches its view as in-process `NSEvent`s, with no real pointer
  and no permission prompt, and its camera is `WKWebView.takeSnapshot`. The host speaks
  a line protocol (`send`, `evaluate`, snapshot, title-bar stills), the one gui-demo’s
  `backends/macos/host.mjs` already translates DevTools calls into.
  An app may supply its own host that speaks the protocol.
  Metabrowser does, because its host runs the app’s own web view class and configuration
  from `apps/macos/webkit-gate/driver/`, which also serves the WebKit gate and stays in
  Metabrowser.

**Scenarios.** One envelope for every backend:

- shared fields: title, `video` (backend, camera, frame, overlays, output), typing,
  captions, hygiene, lead-in, and tail
- a step schema for each backend: `run` and `comment` for the terminal; `wait`, `hover`,
  `click`, `type`, `key`, and `hold` for GUIs
- either a YAML file or Markdown with YAML front matter.
  The zod model is the source, and its JSON Schema is generated and committed, as
  gui-demo does now.

**What stays in each repository** (the adapter):

- its scenarios, its target map (named selectors), and its hygiene deny rules
- its demo data: fdu’s demo trees and `commit-mtimes.py`; Metabrowser’s corpus clone,
  `profile_metab.py`, and server startup
- its release integration: which release carries the demo, and the Make targets and CI
  steps that call the toolkit’s publish and check

### Release Publishing

`publish` and `check` replace fdu’s `attach_demo` and `demo_check` and #1012’s
`devtools/demo_video.py`:

- `publish --release <tag>` attaches the README copy and the MP4 to a draft release
  through `gh release upload`, without `--clobber`. It reads the assets back, checks
  size and digest, and only then writes the declaration and the README embed.
  It refuses a same-named asset with other bytes and skips one with identical bytes.
- `check` runs offline in lint.
  It checks that the declaration is well-formed, that the README embeds the declared
  image and links the declared MP4 by the tagged URL, and that no demo media is tracked
  in Git. Embeds inside comments or code fences don’t count.
- `check --release` runs online.
  It requires the release to be published and every declared asset to be uploaded with
  the declared size and digest.

The declaration is one small JSON file with the same fields in both repositories.
Which release carries the demo stays each repository’s choice: Metabrowser attaches it
to the macOS app’s release; fdu to its own release.

### API Changes

None in either product.
The repositories’ build interfaces change: fdu’s `cli-animate-check` Make target and its
CI step call the published toolkit, and Metabrowser’s `make demo` and `make demo-check`
call it in place of `explorations/gui-demo` and `devtools/demo_video.py`.

## Implementation Plan

Each phase is one stack of pull requests, in the toolkit’s repository and the consumer
repository it names.

### Phase 1: Extract cli-animate as the Toolkit, Terminal Only

- [ ] Create the toolkit repository from `packages/cli-animate` with its history
  (`git filter-repo --subdirectory-filter`), under the chosen name.
- [ ] Replace `playwright-core` with a raw DevTools Protocol session, ported from
  gui-demo’s `backends/chrome/browser.mjs`.
- [ ] Add provenance to receipts (commit, dirty state, digests).
  Store paths relative to the scenario, and run commands with an allowlisted
  environment.
- [ ] Move the fdu examples and `commit-mtimes.py` back to fdu.
  Make the typing model’s calibration text generic.
- [ ] Add a test that the terminal pipeline renders a fixture cast to the same composite
  frames before and after the transport change.
- [ ] Release it to npm.
  fdu depends on that version and deletes `packages/cli-animate`. fdu’s demo still makes
  and verifies.

### Phase 2: Fold In the GUI Core and Backends

- [ ] Port gui-demo’s core to TypeScript in the toolkit: track, composition, overlays,
  pointer, cadence, the verify checks, and the scenario envelope.
  Fold the borrowed files back into their sources, and keep the 50 fps GIF and the WebP
  profile.
- [ ] Add the Chrome backend and the macOS window backend, with the host protocol and
  the generic Swift host.
- [ ] Move gui-demo’s node tests with the code.
  Add the same-frames test for a recorded GUI take.
- [ ] Release it. Metabrowser depends on that version, keeps its adapter (scenarios,
  targets, corpus, `profile_metab.py`, and its host behind the protocol), and deletes
  the toolkit code from `explorations/gui-demo`. Metabrowser’s quick demo makes and
  verifies on both backends.

### Phase 3: Shared Release Publishing

- [ ] Add `publish`, `check`, and `check --release` to the toolkit, from #1012’s logic
  and fdu’s `attach_demo` and `demo_check`, with their tests.
- [ ] Metabrowser’s Make targets call them, and `devtools/demo_video.py` goes.
- [ ] fdu’s release flow calls them.
  fdu’s README embeds the GIF from its release, and `docs/media/fdu-demo.gif` leaves the
  tree.

## Testing Strategy

- **Unit tests in the toolkit:** cli-animate’s node tests and gui-demo’s node tests move
  with their code. The typing, pointer, and cadence tests pin their seeded outputs, so a
  port that changes a draw fails.
- **Same frames:** for one recorded terminal take and one recorded GUI take, the
  extracted toolkit’s composite frame hashes match the old toolkit’s. The takes are
  fixtures, so this needs no filming.
- **Toolkit CI:**
  - Linux and macOS runners run the unit tests and the terminal end-to-end test with
    asciinema, ffmpeg, and Chrome.
  - The Chrome backend runs a small scenario against a static page.
  - The macOS window backend builds the Swift host and drives a static page.
    Filming the real app stays local, on a Mac.
- **Consumers:** each repository’s lint runs the offline `check`, and its release flow
  runs `check --release`. Each repository’s demo is made and verified once on the new
  version before its old copy is deleted.

## Rollout Plan

- The toolkit is a first-party package.
  Both repositories record it as a first-party exception to the 14-day cool-off, as
  [SUPPLY-CHAIN-SECURITY.md](../../../../SUPPLY-CHAIN-SECURITY.md#audited-first-party-exceptions)
  describes for Metabrowser, with a reviewed row for each release they adopt.
- Each phase ends with a consumer repository on a released version and its old copy
  deleted, so there is never a period with two maintained copies.
- The agent skill ships with the package, and `<tool> skill` prints it, as cli-animate’s
  does. Each repository can install it with its usual skill setup.

## Open Questions

1. **Name and home.** The toolkit needs a name that covers more than terminals, and a
   repository. cli-animate’s npm name is unclaimed, but the scope is now wider.
2. **npm or Git dependency.** Publish to npm (the plan) or depend on a Git tag?
   npm gives both repositories the same lockfile and audit path they use today.
3. **One scenario envelope.** One schema with a step schema per backend (the plan), or
   keep the terminal’s YAML and the GUI’s Markdown front matter as separate formats?
4. **The generic macOS host.** Ship a generic Swift host in the toolkit (the plan), or
   leave the macOS window backend to app-supplied hosts only?
5. **fdu’s GIF.** Move fdu’s README GIF to its release (the plan, matching the goal of
   no media in Git), or keep fdu’s current layout?
6. **cli-animate’s history.** Carry its history into the new repository with
   `git filter-repo` (the plan), or start fresh with a pointer to fdu?
7. **Order.** Phase 1 needs nothing from Metabrowser.
   Should Phase 3 (release publishing) come before Phase 2, so both repositories stop
   adding media to Git sooner?

## References

- [GUI demo toolkit README](../../../../explorations/gui-demo/README.md), including
  [Borrowed Files](../../../../explorations/gui-demo/README.md#borrowed-files)
- [Research: Scripted Demo Videos of the Metabrowser GUI](../../research/research-2026-11-29-gui-demo-videos.md)
- The README demo plan and its publish path: draft
  [#1011](https://github.com/jlevy/metabrowser/pull/1011) and
  [#1012](https://github.com/jlevy/metabrowser/pull/1012)
- fdu’s [cli-animate](https://github.com/jlevy/fdu/tree/main/packages/cli-animate), its
  plan `packages/cli-animate/docs/project/specs/active/plan-2026-10-04-cli-animate.md`,
  and its release guide `docs/project/guides/release-process.md`

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
