# Plan for the Native macOS App

**Date:** 2026-11-10 (last updated 2026-12-30)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Active and substantially implemented on `main` under epic `mb-1apq`
(sub-epics `mb-ycjx` Host Mode and `mb-s0o6` Web Panes).
The initial spike and v1 stack merged on 2026-11-13, and the first alpha `macos-v0.1.0`
shipped (`9be96cd39`, `mb-hijo` closed).
Subsequent landings delivered desktop handoff, `open_in`, skill instructions, Open
Folder…, Open URL…, and Open Recent (#539, #540, #546, #560, #562, #582), native folder
switching (#578), native Setup and Doctor (#1000, #1029, #1036), navigation history,
title bar, and trackpad swipe polish (#930, #941, #1209), the subcommand CLI contract
cutover (#1170), and `NWPathMonitor` connectivity plus cached mirror session restore
(#1244, `e69b738fa`). The 0.2.0 alpha shipped with a CLI 0.19.0 minimum.
Remaining work includes signed and notarized `macos-v0.3.0` distribution (`mb-e9fm` /
`mb-r3gg`), Host Mode and the live-server registry (`mb-ycjx`), warm folder retention
(`mb-e7im`), clean-account setup verification (`mb-5fp7`), WebKit measurement reruns
(`mb-76nv`), and measured Phase 6 follow-ups.

## Overview

Metabrowser gets a native macOS app: a thin AppKit and `WKWebView` shell over the same
`metab` server that any browser can open.
The app should feel like a first-class Mac app (fast to switch between folders, clear
about which window is which, easy to download and install) while `metab` stays the
product and every capability stays runnable and testable from the command line.

This plan turns three research briefs into tracked work:

- [Native macOS App for Metabrowser](../../research/research-2026-11-08-macos-app-packaging.md)
  chose the shell (a hand-written Swift app), the layering, the runtime strategy, and
  distribution.
- [Server Topology, Lifecycle, and Agent Handoff](../../research/research-2026-11-10-native-app-server-topology.md)
  chose how the app uses servers: a process per root behind a registry, warm folders,
  app-owned servers, native tabs, and one front door for agents.
- [Setup Flows for `metab` and the Native macOS App](../../research/research-2026-11-11-uv-and-macos-app-install.md)
  chose how users get both installed: the CLI first and then the app, or the app first
  with a first-run flow that makes the same CLI install.

It also uses a sister app as a guide: an earlier Electron app by the same author, in a
private repository, with an end-to-end macOS build, signing, and download pipeline and a
carefully designed icon.
What fits is adapted to a modern native toolchain; nothing names or ships that app.

## Goals

- Every window and browser tab says which folder it shows, at a glance.
- Switching between recently opened folders is effortless, in one window or many.
- A user can download a signed, notarized app and open it like any other Mac app.
- Agents can ask Metabrowser to show the user something, and it appears in the app or a
  browser.
- The app and its icon read as a sister of that app.
- Every user-visible behavior has a `metab` route or command with a golden transcript;
  the app adds only platform behavior.

## Non-Goals

- Windows and Linux apps (the earlier brief keeps Tauri as the path if they become
  near-term).
- The Mac App Store: its sandbox rules out serving arbitrary folders and downloaded
  code.
- Choosing the security model for agent-added roots; it is weighed in the briefs and
  decided before Phase 4, which persists added roots.
  Phase 3 does not wait for it, because its front door starts a server for a new root
  only after the user confirms that root in the app.

## Background

The app in `apps/macos/` began as a spike (jlevy/metabrowser#341) that discovers a CLI
install of `metab`, runs one server per folder as a child process, and shows each folder
in a native window. It merged to `main` on 2026-11-13, with the v1 stack above it.

Two problems prompted this plan.
Every window is titled “Metabrowser”, because the served page’s title never names its
folder. And there is no way yet to build something a user can download.

## Design

### Principles

- **`metab` is the product, shells are wrappers.** Data semantics (identity, membership,
  ordering, persisted state) live in routes reached through `metab`; the app renders
  them and adds platform behavior (windows, tabs, menus, the Dock, LaunchServices,
  signing).
- **Modern and native.** Swift 6.3 with strict concurrency, AppKit, `WKWebView`,
  SwiftPM, and Apple’s own tools (`codesign`, `notarytool`, `stapler`, `hdiutil`); no
  third-party runtime dependencies; macOS 26 and later on arm64. The user set the floor
  at the newest release on 2026-11-11, so the app can use current APIs without fallbacks
  for older systems.
- **Effortlessly fast.** Prefetch what the user plausibly needs next; never show a
  spinner within about 50 ms.
- **Adapt the sister app, don’t copy Electron.** Keep its release discipline, variants,
  and icon design; drop what only Electron needs.

### Folder Identity

Every root a server browses has an identity, served by `GET /api/identity` and reached
through `metab --api`:

```json
{
  "short_name": "fdu",
  "full_name": "~/wrk/github/fdu",
  "kind": "folder",
  "kind_label": "Local folder",
  "title": "fdu • Metabrowser"
}
```

- **Local folder:** `short_name` is the folder’s own name (`/` for the filesystem root,
  `~` for the home folder); `full_name` is its path with the home folder as `~`.
- **Cached mirror** (a pure cache location, served by `metab <git-url>`): `short_name`
  is the repository name; `full_name` is the origin abbreviated to `host/owner/repo@ref`
  (or `@` and 12 hex digits for a commit pin), never the path in the cache; `kind_label`
  was “Cached mirror”, now “Cloud mirror”.
- **A repository folder showing a revision** keeps its kind (`git` since mb-4s2y, a
  checkout; it was `folder`) and adds `@<ref>` to `full_name`, by the design in
  [Open Modes](../../architecture/arch-open-modes.md#views); it is not built.
- **Title:** the short name, a bullet (U+2022), and “Metabrowser”.
  The served page uses it as its `<title>`, so browser tabs show it too.
- Phase 3 extends the same route with the process id, boot id, and version that host
  mode needs.

### Window and Tab Titles

- The visible title shows the folder’s short name alone, bold; the app icon’s mark at
  the title bar’s trailing end carries the app’s name (`mb-9xbp`). AppKit draws a system
  title in one style, so the app hides it and draws its own in the title bar.
- The window’s title is the short name too, for the Window menu, Mission Control, the
  window switcher, and accessibility, or the full name while another open folder shares
  the short name. The served page keeps “short name • Metabrowser” as its `<title>`, for
  a browser’s tab.
- A native tab shows only the short name; its tooltip shows the full name.
- The title bar’s trailing end holds the app’s logo, in every window: the app icon’s
  mark alone, the colored M and B without the icon’s squircle, drawn from the icon
  masters’ own outlines (`mb-ndym`, `mb-8cbn`). The light title bar draws deeper tints
  of the mark’s two hues, so each reads at 4:1 or more.
  The mark is 13 points tall (`mb-6bfu`), centered on the window buttons’ row, about 14
  points from the window’s trailing edge (`mb-2x8f`), and a link: a click opens the
  project on GitHub, under a gentle hover with square corners, as the web page’s hovers
  have (`mb-j441`, `mb-2x8f`).
- The full name and kind appear as the subtitle or tooltip, and a local folder sets the
  window’s represented URL, so Command-click, right-click, or VoiceOver’s Show Menu on
  the title opens the path menu.

### Icon and Brand

The app icon is a sister of the sister app’s Figma-designed icon, version 6.

- **Base:** its squircle, gray rim with its bevel, inset near-black panel with its inner
  border and diagonal sheen, and the inner shadow that presses each letter into the
  surface, copied from its Figma originals (SVG exports of the release and canary icons)
  rather than rebuilt from pixels.
- **Mark:** the first half of an M, drawn as `|\/`, then a clean B. The M’s rising
  diagonal ends in a vertical cut, so the partial M’s right side is a vertical face
  parallel to the B’s stem.
  Chosen on 2026-11-11 after side-by-side review: the cut ends the diagonal in a point
  19.337 units below the cap line (of a 512-unit master), and a 34-unit gap, a little
  more than the M’s 31.464 stem, separates the face from the intact B, so the gap reads
  as the M’s missing right stroke.
  The mark is 242 units wide, against the sister app’s 222. The half-M is hand-drawn on
  Reddit Mono Bold’s construction, the face the sister app’s letters are set in; the B
  is Reddit Mono Bold’s own B, which that app also used unedited for its letter.
- **Colors:** gem tones with the sister app’s radiance (its fills’ lightness and
  saturation) in the hue families of Metabrowser’s file-overview colors: a citrine or
  old-gold yellow for the JavaScript brownish yellow, and an amethyst purple for the
  Markdown purple, with the hues warmed or moved toward violet only as far as needed to
  stay radiant without turning lemon or periwinkle.
- **Variants:** a canary icon for pure development builds, local or built on GitHub, and
  the regular dark icon for every release, as the sister app does.
  The canary keeps the sister app’s canary scheme (a gold rim and warm sheen), so the
  two apps’ development builds match too.
- **Source:** SVG masters checked in, generated from the sister app’s SVGs by a
  parameterized glyph generator: the junction style (a gap with a vertical face, or the
  M overlaid on the B with the B’s corner beveled parallel to the M’s diagonal), the gap
  or channel width, the stem, diagonal, and vertex dimensions, the cap line and
  baseline, and the fills are named parameters in one checked-in file, so a tweak is a
  one-line change and a rebuild.
  The chosen values (`junction` gap, `faceTopFlat` 0, `faceDrop` 19.337, `gap` 34) are
  in the release and development parameter files, which differ only in their base; the
  earlier designs stay as alternate parameter files for comparison.
  A script renders every size reproducibly with native tools, with small-size masters if
  16 to 64 px need them.
  The sister app’s own files stay out of this repository.

### Build, Signing, and Distribution

One command produces a downloadable release, adapted from the sister app’s pipeline:

- **Versions:** `apps/macos/VERSION` is the one source, a release is tagged
  `macos-v<VERSION>` (checked against the file in CI), and the build number is the
  commit count, so shallow clones are refused.
- **Variants:** every pure development build, local or from a CI run on a branch, pull
  request, or `main`, is the dev variant (`build/dev/Metabrowser.app`,
  `io.github.jlevy.metabrowser.dev`, the canary icon, and a `-dev` suffix on any URL
  scheme). Only the release path (`make release`, `make notarize`, or an explicit
  `VARIANT=release` on the command line; a stray environment variable is ignored)
  produces the release variant (`build/release/Metabrowser.app`,
  `io.github.jlevy.metabrowser`, the regular dark icon).
  Amended 2026-11-11 at the user’s request: both are named Metabrowser, and the canary
  icon and the About box’s first line (“Development build” or “Release”, then the
  version, build, and commit) tell them apart.
  Amended 2026-11-12 at the user’s request (`mb-d71s`): both keep their files in folders
  named Metabrowser, server logs in `~/Library/Logs/Metabrowser/`, Apple’s place for
  them, which Console.app lists, and the saved session in
  `~/Library/Application Support/Metabrowser/` instead of a folder named by the bundle
  identifier, so a development build and a release restore the same windows.
  Their settings and recent folders stay apart by bundle identifier.
  Files saved by earlier, unreleased builds in `Metabrowser Dev/` or the bundle
  identifier’s folder are not moved.
  One name has a cost: the two bundles cannot both sit in `/Applications` under it, so a
  development build normally runs from `build/dev/`. The app’s README
  ([Variants](../../../../apps/macos/README.md#variants)) has the details.
  The DMG check refuses a release image with the canary icon or without the published
  one. Two installed copies therefore never share defaults or a scheme, and a development
  build is never mistaken for a release.
- **Signing:** Developer ID with the hardened runtime and a secure timestamp, inside
  out, never `--deep`; the build fails if any entitlement appears, since a `WKWebView`
  shell needs none; ad-hoc signing for development builds.
- **Notarization:** `notarytool --wait --output-format json`, with the status read from
  the JSON and the notary log always saved, using a keychain profile locally or an App
  Store Connect API key in CI, then stapling and a Gatekeeper assessment.
  A three-state `NOTARIZE` setting lets pull requests build without secrets while a
  release tag can never skip notarization silently.
- **Preflight:** an official build checks for a Developer ID identity, notary
  credentials, the published icon, and a clean tree before it compiles, and lists every
  problem at once.
- **Packaging:** a DMG built with `hdiutil` alone, holding the app, an Applications
  link, and the app icon as the volume icon, signed, notarized, and stapled, with a
  SHA-256 checksum written after stapling; a downloader-style check attaches it
  read-only and verifies its contents, signatures, staple, and Gatekeeper result.
  A fixed DMG window layout needs a `.DS_Store` that Apple’s tools cannot write, so
  Finder arranges the window.
- **Distribution:** a draft GitHub release that a person publishes, marked not latest so
  it never displaces the `metab` releases, and a generated cask for a personal Homebrew
  tap.
- **CI:** the `macos-app` workflow builds and tests the dev variant and rehearses the
  release with an ad hoc signature on pull requests and `main` pushes that touch the
  app, and `publish.yml` runs only for the Python package’s `v<version>` tags, so a
  macOS tag never triggers a PyPI publish.
  The user approved both for the v1 milestone (`mb-x4fy`). A release job that, on a
  `macos-v*` tag, signs, notarizes, and drafts the release from secrets held in a
  protected environment still waits for the user’s approval and the credentials (Open
  Questions).
- **What a downloader needs:** the app uses a `metab` CLI install and shows the install
  command when it finds none; Phase 5 adds a first-run flow that makes that install for
  the user.
- **Status:** on `main` since jlevy/metabrowser#341, and tested end to end only with an
  ad hoc signature. The build Mac has no Developer ID identity, so the first real release
  needs one installed, plus notary credentials (`mb-e9fm`).

### Servers, Switching, and Agents

The server-topology brief’s recommendations, in brief:

- **A process per root** behind a registry contract (a root is an origin, at most one
  live server per root).
  A shared multi-root process stays a gated later option, since it would save only about
  65 MB and 1 s of CPU per root.
- **Warm folders:** keep a folder’s server after its window closes, budgeted by measured
  footprint and idle CPU; web views (155–210 MB each) are discarded first.
- **App-owned servers,** so privacy prompts name the app with a stable identity; servers
  the CLI starts exit when idle.
- **Native tabs across folders**, a tabs-or-windows preference, and a quick switcher.
- **One front door for agents,** `metab TARGET --present`, which hands off to the app
  through LaunchServices, navigates a live page, starts a server and opens a browser, or
  prints a link, and reports which.
  Sandboxed agents run it outside their sandbox or through an optional MCP adapter.

## Implementation Plan

Each phase is a pull-request boundary.
Core `metab` work and native app work both go to `main`, each through its own pull
requests.

### Milestone: v1, a Usable App

On 2026-11-11 the user asked for the spike to become a full, usable app that meets the
tbd coding guidelines.
`mb-s4y1` tracks that milestone.
It draws its items from Phases 1, 2, and 5. Its work landed as a native GitHub stack,
each layer a pull request whose base was the layer below: jlevy/metabrowser#341 (the
spike, with CI and the review fixes), jlevy/metabrowser#359 (everyday use),
jlevy/metabrowser#361 (setup), jlevy/metabrowser#362 (guidelines and robustness),
jlevy/metabrowser#363 (the engine gate’s record), jlevy/metabrowser#377 (the final
review’s fixes), and the window layers jlevy/metabrowser#384 and jlevy/metabrowser#388.
The stack merged to `main` on 2026-11-13. Steps 1 to 8 below have merged, though step
5’s gate ran and failed and what follows is open (`mb-gvtw`, `mb-76nv`). Step 9 is under
way: on 2026-11-14 the check ran on `main` at c098e6a8. Flow 1 from PyPI waits on a
published 0.13.0, because the app refuses 0.12.0 by design.
The checks that need the owner’s clicks are scripted locally, as `mb-hwxu`’s notes
record, and wait for the owner.
The stale setup-flow stand-ins it found were fixed in jlevy/metabrowser#436 (`mb-jeb5`).

The steps run in this order, which the beads record as dependencies:

1. **CI** (`mb-x4fy`): a workflow that builds and tests the app on a macOS runner and
   rehearses an ad hoc release with the DMG check, and a gate that keeps `publish.yml`
   to the Python package’s `v<version>` release tags.
   The user approved both for this milestone.

2. **Review fixes** (`mb-o2kn`): every finding of the first review round on #341.

3. **Coding guidelines** (`mb-nns2`): tbd has no Swift guideline, so its
   language-neutral rules apply: general coding and comments, error handling, testing
   and TDD (decision logic in `ShellCore`, with tests), filesystem, release engineering,
   supply chain, and backward compatibility.

4. **Robustness:** health checks before attaching and server stderr written to the log
   (`mb-1poj`); no server outliving a crashed app (`mb-hwa9`); and the variant gaps in
   the sources (`mb-9xl0`). The first plan reaped those servers at the next launch until
   host mode’s stdin-EOF exit (`mb-qzny`) replaced that.
   Review on jlevy/metabrowser#362 showed that a reaper cannot tie a recorded process id
   to the process it later signals, so the stdin-EOF exit came first:
   `metab --exit-on-eof` (jlevy/metabrowser#366), a serve-mode flag, stops the server
   when its stdin closes, and the app starts every server with it and holds the pipe, so
   the kernel ends each server however the app ends.
   Host mode keeps its other parts in Phase 3.

5. **Engine gate** (`mb-gvtw`): the WebKit measurement gate the packaging brief sets
   before the Swift shell grows further.
   The large-content cases measured in Chrome (see
   [rendering large content](../../../arch-large-content-rendering.md)) are run in the
   app’s `WKWebView` and recorded beside the Chrome numbers with their method, and
   `window.print()` and drag and drop are checked by hand.
   A failure goes back to the brief’s fallback, Electron, before steps 6 and 7.

   The gate ran on 2026-11-11 and failed; the numbers and method are in
   [the app’s architecture](../../architecture/arch-macos-app.md#measured-in-webkit).
   Its largest failure, the source view’s Load more at 4.5 to 5.8 times Chrome, has a
   measured cause and a core fix (`mb-551q`, merged in jlevy/metabrowser#367). After it,
   the gate’s Load more row still measured 2.25 to 2.46 times Chrome (the
   jlevy/metabrowser#367 record), and the first-click probe 2.45 to 2.51 times
   ([rendering large content](../../../arch-large-content-rendering.md)), because the
   column is laid out again when the gutter gains a digit (`mb-dl7d`). The gate reruns
   under normal conditions (`mb-76nv`). The binary view’s forced layout is tracked
   separately (`mb-pzy2`). The gate’s checks also found that the page’s Print button and
   a dropped file did nothing; jlevy/metabrowser#359 fixed both (`mb-j3eu`, `mb-3h2m`).
   Steps 6 and 7 went ahead meanwhile; whether the failures that remain after the rerun
   call for the fallback is the owner’s decision.

6. **Setup:** the first run without `metab` (`mb-su30`), the version policy (`mb-895s`),
   and the disk-image notice (`mb-3n79`), as Phase 5 describes, and both flows in the
   installation guide (`mb-2hqz`).

7. **Everyday use:** opening a file (`mb-tssz`), recents (`mb-cqxd`), native tabs
   (`mb-ssed`), and lazy session restore (`mb-lc8c`). Recents were the list macOS keeps
   through `NSDocumentController`, behind the Dock menu and File > Open Recent, which
   replaced the app’s own list in `UserDefaults`. **Superseded on 2026-11-18 for File >
   Open Recent:** it now lists `metab`’s recent targets
   ([Phase 4](#phase-4-recent-targets-the-switcher-and-the-mcp-adapter)), and only the
   Dock menu is still macOS’s list.

8. **Independent review** (`mb-niod`): the strong tier reviews the upgraded app (senior,
   security, and correctness), and every finding is addressed, with follow-up rounds
   until a round finds nothing new.
   Done: reviews C, D, and E on jlevy/metabrowser#363 covered the whole app and were
   addressed in jlevy/metabrowser#377, whose own follow-up rounds ended with approvals.

9. **End to end** (`mb-hwxu`): the dev and release-rehearsal builds are rebuilt and,
   with fresh app settings on the build Mac, run through both setup flows, an old
   `metab`, a launch from the disk image, and every manual check the earlier steps
   record. Other macOS versions, standard accounts, and a Mac without the Command Line
   Tools (`mb-5fp7`), and Gatekeeper with a Developer ID build (`mb-e9fm`), are not
   covered; that is v1’s named limitation.

Outside the milestone, each for a stated reason:

- warm folders (`mb-e7im`), which wait on the tracker fix (`mb-z46o`);
- host mode and the agent front door, which are Phase 3;
- the app-private runtime (`mb-lrcd`), which is optional;
- “Install for me” (`mb-34oi`), which waits on the clean-account matrix (`mb-5fp7`);
- the clean-account matrix itself (`mb-5fp7`), which needs other machines and accounts;
- a Developer ID release (`mb-e9fm`), which needs the owner’s certificate.

### Phase 1: Identity, Titles, Icon, and a Downloadable Build

- [x] Folder identity model and `GET /api/identity`, with goldens (`mb-n9p6`), merged in
  jlevy/metabrowser#353.
- [x] The page title is `<short name> • Metabrowser` (`mb-2agt`), in the same pull
  request.
- [x] Native window title, tab title, subtitle, and proxy icon (`mb-wgl7`), merged in
  jlevy/metabrowser#341; the title shows the short name alone since
  jlevy/metabrowser#391 (`mb-9xbp`).
- [x] App icon in the sister app’s style, from its vector originals, merged in
  jlevy/metabrowser#341.
- [ ] Hand-tuned 16 and 32 px icon masters, if review shows they are needed (`mb-mpm3`).
- [x] Adopt the sister app’s build, signing, and download pipeline for the Swift app
  (`mb-nnhs`), merged in jlevy/metabrowser#341.
- [ ] Developer ID signing, notarization, a DMG, and a Homebrew cask (`mb-e9fm`): the
  The 0.1.0 and 0.2.0 alphas shipped with ad hoc signatures.
  The first signed and notarized release (`macos-v0.3.0`, `mb-r3gg`) depends on the
  published CLI and owner checks in the
  [publishing plan](plan-2026-11-16-macos-app-publishing.md#rollout-plan).
- [x] Development builds with their own bundle id, scheme, and icon (`mb-9xl0`), merged
  in jlevy/metabrowser#362.
- [x] A macOS CI job (`mb-x4fy`), approved for the v1 milestone and merged in
  jlevy/metabrowser#341; a signed release workflow comes later.
- [ ] tbd desktop guideline updates from what that pipeline teaches (`mb-s5ay`).

### Phase 2: Warm Switching in the Shell

- [x] Fix the activity tracker’s idle cost first (`mb-z46o`, merged in `9b7c934b0`).
- [ ] Keep folders warm after their windows close (`mb-e7im`).
- [x] Native tabs across folders with a tabs-or-windows preference (`mb-ssed`), merged
  in jlevy/metabrowser#359.
- [x] Lazy session restore (`mb-lc8c`), merged in jlevy/metabrowser#359.
- [x] Open a file from `open -a` and select it inside its folder (`mb-tssz`), merged in
  jlevy/metabrowser#359.
- [x] Health-check servers before attaching; send stderr straight to the log
  (`mb-1poj`), merged in jlevy/metabrowser#362.

### Phase 3: Host Mode, the Registry, and the Agent Front Door

A release-scoped slice of the front door, delivered through LaunchServices before host
mode, with GitHub URLs in the app, is
[Opening Anything from the CLI and the App](plan-2026-11-17-open-anything-from-cli-and-app.md).

No root is admitted on an agent’s request alone.
Socket ownership authenticates the user, not the agent, so a request through the front
door, by rendezvous or by link, may present a root the app already has open or warm, or
one with a live server the app can attach to.
For any other root, the app starts a server as its own child only after the user
confirms that root in the app.

- [ ] Host mode: a ready line after bind, sticky ports, a stdin token, and idle exit
  (`mb-qzny`), generalizing the VS Code host design (`mb-x4y5`); its stdin-EOF exit
  already ships as `metab --exit-on-eof` (jlevy/metabrowser#366). No client’s
  credential, the app’s web views included, is a cookie, since a page can send a cookie
  to every port on its host whatever its data store or host name.
  The credential is a token in the `Authorization` header that one shell helper adds
  only to requests for the page’s own origin, with redirects refused; host mode also
  gates the first page load and the event stream (the topology brief’s Tokens across
  ports) and passes the cross-port check under Testing Strategy.
- [ ] The live-server registry with a per-root find-or-start lock (`mb-5xi4`).
- [ ] Control verbs on an owner-only socket: identity, present, clients, close
  (`mb-1zyp`).
- [ ] Pages follow `navigate` events and reload once on a new boot id (`mb-54r1`).
- [ ] The agent front door, `metab present` (formerly `metab TARGET --present`), which
  reports a declined confirmation as blocked (`mb-idri`; Phase 1 LaunchServices delivery
  shipped in #540, #582, and #1170; registered-root reuse and confirmation remain open).
- [ ] The app’s `metabrowser://` scheme, rendezvous handler, and attach, with that
  confirmation (`mb-rtgh`).
- [x] The skill uses the front door and documents sandbox settings (`mb-ko5d`, #562).

### Phase 4: Recent Targets, the Switcher, and the MCP Adapter

#### Recent Targets

**Status:** Built (`mb-40k4`), except the items unchecked below.
[Recent Targets](../../architecture/arch-recent-targets.md) is the design and holds the
format; this section records what was decided and why.

The owner asked, on 2026-11-18:

> “Why do I not see all the recent folders in Open recent in the menu on the macos app?
> Can we save these in our configurations somewhere?
> It should be compatible with both the CLI and the native app so that the logic can be
> reused, e.g. for other shells in the future, around the CLI, or for features in the
> CLI where recently open folders are useful, even if right now it will primarily be a
> native app feature.”

**Why folders were missing.** File > Open Recent drew macOS’s recent-documents list
(`NSDocumentController`), and four things kept folders out of it:

- macOS caps the list at the length System Settings gives recent documents, which is 10
  unless it was changed; `NSDocumentController.maximumRecentDocumentCount` answered 10
  on the owner’s Mac on 2026-11-18.
- Only a folder the app itself was asked to open was registered.
  A folder served by `metab` in Terminal never reached the list.
- A folder restored with the last session was not registered again, so a folder that
  stayed open across launches fell off as ten others were opened.
- macOS keeps the list per bundle identifier, so a development build and a release each
  had their own.

**Decisions:**

1. **`metab` keeps the list, and every shell reads it through `metab`.** Membership,
   order, and the cap are data semantics, which the
   [parity rule](../../../../AGENTS.md#cli-and-functional-ui-parity) gives to `metab`
   and a golden, and a second shell or a CLI feature then gets the same list for free.
   The app runs `metab --recent --json` and draws what it answers.
2. **The store holds recent targets, not only folders.** An entry is a root and the
   [mode](../../architecture/arch-open-modes.md#the-three-modes) it was opened in,
   `folder` or `mirror`: a folder by its open root, or a repository by its address.
   The modes, roots, and views are those of
   [Open Modes](../../architecture/arch-open-modes.md).
   An entry never records a view, so a recent folder reopens on its working tree, and it
   may record where the open pointed, its `target`, beside the key.
   The owner’s File menu, specified on 2026-11-18, needs both (`mb-387v`):
   - **Open Folder…** opens a folder, a checkout of a GitHub repository included.
   - **Open URL…** opens a supported GitHub URL (`mb-m4mg`).
   - **Open Recent** opens any recent item, folders and GitHub targets alike.
3. **An entry’s key is the app’s session key.** `mode` and `root` together are
   `SessionRoot.key` (jlevy/metabrowser#539): a folder’s resolved path, or exactly
   `https://github.com/<owner>/<repo>`, never a ref, a pull request, or a pin.
   One entry is therefore one window, and reopening one that is open brings it forward.
4. **A serve records itself, and only an open changes the order.** `metab ROOT` records
   its root just before its `Serving` line, so the command line and the app record
   through the one server start they share.
   The app adds one call, `metab FOLDER --recent-add`, for a folder the user opens while
   it is already open, where no server starts.
   The owner decided on 2026-11-18 that a restore is not an open: the windows brought
   back at launch, Retry, Restart Server, and an upgrade’s restart do not record, so the
   app starts those servers with `METABROWSER_RECORD_RECENT=0`. The same variable keeps
   benchmark, test, and development servers out of the list, also the owner’s decision.
   **Superseded by `mb-1q02`:** a serve records itself only when run at a terminal or
   told to, so the agents’, tests’, and tools’ serves that had crowded out the user’s
   opens record nothing.
   The app records every open itself, once, with `metab ROOT --recent-add` as it shows
   it, and starts every server with `METABROWSER_RECORD_RECENT=0`; a restore is still
   not an open. [What Records](../../architecture/arch-recent-targets.md#what-records)
   has the rules.
5. **Repository windows are recent targets.** jlevy/metabrowser#539 kept them out of
   Open Recent because the app registered only folders with macOS. The server it starts
   for a link now records the repository, with no code in the app, so that rule is
   dropped. Since `mb-1q02` the app records it, as it records every open (decision 4).
   The app lists a repository entry once its build opens links, which it knows from
   `MetabrowserOpensURLs` in its `Info.plist`, the key that pull request adds.
   Repository windows still stay out of the saved session, which names folders by path.
6. **The list lives in the configuration directory**, in a file of its own beside
   `config.yml`: `recent-targets.yml`. The owner decided this on 2026-11-18. It is
   history the user would miss, which rules out the cache, and the configuration
   directory is the one durable place `metab` already has, with its override, its
   owner-only checks, and its test isolation.
   The alternative weighed was the XDG state directory, the conventional home for such a
   file, at the cost of a third storage root.
7. **Nothing looks at a listed folder.** Listing never checks whether a folder still
   exists, because a look can raise a macOS privacy prompt or hang on a dead volume.
   A folder that is gone is forgotten when the reader tries to open it.
8. **The Dock menu lists the same targets.** The owner decided on 2026-11-18 that the
   Dock icon’s menu and File > Open Recent list the same items while the app runs, so
   `applicationDockMenu` draws from the same answer and the app no longer registers
   folders with `NSDocumentController`. The first version of this decision, on the pull
   request, kept macOS’s own list in the Dock; it is superseded.
9. **The file is YAML with a format string.** The owner asked, on 2026-11-18, for
   configuration files that a person can read and that carry “a very simple format
   string … that is self-describing but simple”, updated only “when a new incompatible
   format arises”. The list is YAML, as `config.yml` is, and its `format` follows the
   application home’s convention in `cache/layout.py`: an append-only history, a
   migration from each format to the next, and a refusal of a newer one.
   Metabrowser’s strings are `mfNN`, to tell them from tbd’s `fNN`, and this file starts
   at `mf01`. A new field on an entry keeps the string, since every reader keeps a field
   it does not know; a new mode or key raises the number, and a file holding one a
   reader does not know is left alone as a newer release’s. Applying the spelling to
   `layout.yml` and `config.yml`, which are `f01`, is `mb-3x6y`.
10. **No route serves the list yet.** The owner decided this on 2026-11-18: only
    `metab --recent --json` reads it, until the switcher’s design says what a page may
    learn of the user’s other roots.

**Work:**

- [x] The store, its bounds, and its concurrency (`recent_targets.py`), with
  `metab --recent`, `--recent-add`, `--recent-forget`, and `--recent-clear`, and a
  golden (`mb-40k4`).
- [x] Every serve records its root, in both modes (`mb-40k4`).
- [x] File > Open Recent lists `metab --recent --json` (`mb-40k4`).
- [x] An entry’s optional `target`, where its open pointed, outside the key: a folder
  writes the file or the `--path` named inside it, and every entry’s is checked to lie
  inside its root (`mb-40k4`). The newest open’s target replaces the entry’s last one.
- [x] One function decides a folder’s open root for both a serve and `--recent-add`:
  `resolve_local_open` in `cli/common.py`, which today serves the folder named or a
  file’s folder (`mb-40k4`).
- [ ] Record the resolved root: the open-modes resolver (`mb-2wfk`) replaces
  `resolve_local_open`’s body, and the list then records the repository’s root with the
  path named as its `target`. Nothing in the store changes.
- [ ] Write a mirror’s `target`, the canonical web URL of a pull request, a ref, a
  commit, or a file, from `ProviderUrlReducer.web_url` (jlevy/metabrowser#540), so Open
  Recent reopens a pull request and not only its repository, and Open URL… can offer
  recent GitHub targets (`mb-m4mg`). This release already reads and keeps one
  (`mb-8bds`). Until then Open URL… offers the recent entries whose mode is `mirror`.
- [ ] Record a checkout’s repository with a folder entry, a new field that keeps `mf01`,
  so Open URL… can offer the checkout beside the mirror, as
  [the File Menu](../../architecture/arch-open-modes.md#the-file-menu) of the open-modes
  design says.
- [x] The owner’s File menu: rename Open… to Open Folder…, and add Open URL… (`mb-m4mg`,
  after jlevy/metabrowser#539), beside the Open Recent built here (`mb-387v`; merged in
  jlevy/metabrowser#560).
- [x] Restore repository windows with the saved session: cached mirror session restore
  with async cache gating landed in #1244 (`mb-twfd`, `e69b738fa`,
  `SavedSession.swift`); pin-preserving saved-tab restore review stays in open bead
  `mb-682q`.

This replaces the “persist recent and added roots in `metab`” half of `mb-a5ru`. What is
left of that bead is the route below and which roots skip Phase 3’s confirmation.

#### The Switcher and the MCP Adapter

- [ ] A route that serves recent targets to a page, for a switcher in the browser, once
  the security model says what a page may learn of the user’s other roots: a route would
  give every page of every served root their names, over a loopback port that asks for
  no credential (`mb-a5ru`).
- [ ] Quick folder switcher, listing recent targets with live servers from the registry
  (`mb-9lf4`). The switcher’s membership and order come from `metab`, so it needs no
  shell-only exemption.
  The app’s native switching (a window that shows any open folder, the title as a
  chooser, and a switcher panel) is
  [its own plan](../done/plan-2026-11-18-macos-folder-switching.md), which needs neither
  the route nor the registry, and takes a shell-only exemption, `app.folder-chooser`,
  until the registry exists.
- [ ] An optional MCP stdio adapter over registered routes (`mb-5lgp`).

### Phase 5: Setup, Runtime, and Updates

The two standard setup flows come first; see the
[setup flows brief](../../research/research-2026-11-11-uv-and-macos-app-install.md).

- [x] Flow 1, CLI first: `uv tool install metabrowser`, then the DMG or the cask,
  documented in the installation guide (`mb-2hqz`), with required minimum `metab`
  version, upgrade commands, and server restart (`mb-895s`), plus disk-image launch
  detection (`mb-3n79`) and native Setup and Doctor (#361, #1000, #1029). Clean-account
  verification stays in `mb-5fp7` below.
- [x] Flow 2 (copyable commands), app first with no CLI: copyable commands for only the
  missing steps, continuing by itself when `metab` appears (`mb-su30`, merged in #361,
  #1000, and #1029).
- [ ] Flow 2 (“Install for me”): an “Install for me” button that runs the user’s uv, or
  a signed uv inside the app, to make Flow 1’s CLI install (`mb-34oi`). Its Reinstall
  and Remove stop the app’s servers on that install, then change nothing while the
  registry lists another server using it: the app names each one and its owner, asks the
  user to stop it, and checks again, and it never signals a server it did not start.
- [ ] Narrowed: an optional app-private runtime from a bundled uv and a hash-pinned
  `pylock.toml`, for offline, managed, or hash-pinned setups, built only on demand
  (`mb-lrcd`).
- [ ] The WebKit measurement gate against the Chrome-measured bounds, run in v1
  (`mb-gvtw`): it ran on 2026-11-11 and failed (jlevy/metabrowser#363), and it reruns
  under normal conditions (`mb-76nv`); the broader owner acceptance stays `mb-etqi`.
- [ ] Updates: cask upgrades and an in-app notice, Sparkle later (`mb-fl72`). Each
  installed copy has one updater, and an update replaces the bundle whole.
- [ ] A clean-account matrix for both flows, on macOS 26 and later, admin and standard
  accounts, with and without the Command Line Tools (`mb-5fp7`).
- [ ] Optional: a separate bundle id for release-rehearsal builds (`mb-nneo`).
- [ ] The project-plugin trust spec (`mb-m1mw`), now the Repository Plugins design and
  Phase 4 of
  [Plugin sources, process isolation, and out-of-process plugin environments](plan-2026-11-12-plugin-sources.md),
  whose Phase 2 extends the app’s plugin settings and whose Phase 0 has `metab --doctor`
  report a state home that differs between a Terminal and the app’s servers.
- [ ] Later, once both flows pass: `metab` installs, reports, and removes the app from
  the notarized release ZIP, verifying it itself because a command-line download carries
  no quarantine (`mb-92d9`), with the ZIP and a release manifest beside the DMG
  (`mb-5jr9`); the Applications-folder bundle-id lookup (`mb-56nq`) is closed.

### Phase 6: Measured Follow-Ups

- [ ] Measure what the topology brief left open (`mb-3vpj`).
- [ ] A rootless, pre-imported spare process (`mb-bbod`).
- [ ] `replace_root` keeps about 85 MB more than closing a runtime (`mb-58sk`), which
  matters to session-scoped roots (`mb-vmzy`).
- [ ] A persisted index, if re-walks stay common (`mb-omhf`).

## Testing Strategy

- **Core:** unit tests for identity derivation; golden transcripts through `metab --api`
  for every new route; browserless golden sessions for page behavior such as following
  `navigate`; `devtools/check_parity.py` for parity rows.
- **Credentials:** a page from one server sends none of its credentials to any other
  port, in the app’s `WKWebView`, Safari, and Chrome.
  The check covers a subresource, a redirect, a navigation, and a `fetch`, each both to
  the page’s own host name on another port and to a sibling host name, and a listener
  that records request headers whatever `Host` it receives.
- **Shell:** `ShellCore` unit tests for every model and policy (titles, warm budgets,
  restore order), live tests against a real `metab`, and fresh-launch runs: a first
  launch with settings cleared, a second folder through `open -a`, reopening a folder,
  quitting with no leftover server, and relaunching with saved settings.
- **Release:** `codesign --verify --deep --strict`, `spctl --assess`, `hdiutil verify`,
  and a downloaded-DMG install on a clean account before each published release.
- **Visual:** title bar and icon checks by screenshot in light and dark mode, key and
  non-key windows, and icon legibility at 16 to 1024 px.

## Rollout Plan

- Core pull requests merge to `main` after review and CI, and ship with the next `metab`
  release.
- Native app pull requests merge to `main` the same way, at the user’s word; the first
  of them, the v1 stack, merged on 2026-11-13.
- The `macos-app` workflow builds, tests, and rehearses the app (`mb-x4fy`). Signed
  releases are built locally until a release workflow is approved, and published only on
  the user’s explicit go-ahead: notarizing and publishing reach Apple and GitHub.

## Open Questions

- Which Developer ID certificate and notarization credentials should releases use, and
  should a signed release workflow be added under `.github/`? Answered on 2026-11-16 in
  the [publishing plan](plan-2026-11-16-macos-app-publishing.md#open-questions), Q1 and
  Q2: an App Store Connect team API key stored as a keychain profile, 0.1.0 signed on
  the owner’s Mac, and a tag-triggered release workflow for the next release.
- Once the WebKit gate reruns (`mb-76nv`), do its remaining failures call for the
  brief’s Electron fallback, or do engine-specific fixes (`mb-dl7d`, `mb-pzy2`) suffice?
  The owner decides (`mb-gvtw`).
- Should `ExecutableTrust` trust an executable the `admin` group can change, as in a
  standard Homebrew prefix (`mb-6d4r`)? Today it refuses one.

## References

- Research:
  [Native macOS App](../../research/research-2026-11-08-macos-app-packaging.md),
  [Server Topology, Lifecycle, and Agent Handoff](../../research/research-2026-11-10-native-app-server-topology.md),
  [Setup Flows for `metab` and the Native macOS App](../../research/research-2026-11-11-uv-and-macos-app-install.md)
- Code: `apps/macos/README.md`, `skills/metabrowser/SKILL.md`,
  [Views, Models, and Routes](../../architecture/arch-views-models-routes.md)
- tbd guidelines: `macos-webview-shell-patterns`, `desktop-python-runtime-patterns`,
  `electron-app-development-patterns`
- Pull requests: jlevy/metabrowser#341 (spike), jlevy/metabrowser#352 (research and this
  plan), jlevy/metabrowser#353 (folder identity), jlevy/metabrowser#357 (the v1
  milestone), the v1 stack above the spike: jlevy/metabrowser#359,
  jlevy/metabrowser#361, jlevy/metabrowser#362, jlevy/metabrowser#363,
  jlevy/metabrowser#377, jlevy/metabrowser#384, and jlevy/metabrowser#388, the core
  changes it needed: jlevy/metabrowser#366 (`--exit-on-eof`) and jlevy/metabrowser#367
  (`mb-551q`), and the title-bar follow-ups: jlevy/metabrowser#391,
  jlevy/metabrowser#398, and jlevy/metabrowser#403

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
