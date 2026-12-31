---
title: macOS First-Run CLI Setup, Five-Tab Settings Redesign, and Bidirectional Compatibility
description: Plan for streamlining first-time macOS app onboarding, redesigning the Settings window into five focused tabs, enforcing symmetric CLI and app version compatibility, and aligning installation documentation.
date: 2026-12-30
status: Approved
---
# Feature: macOS First-Run CLI Setup, Five-Tab Settings Redesign, and Bidirectional Compatibility

**Date:** 2026-12-30 (last updated 2026-12-30)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Approved and in progress under sub-epic `mb-3xd8` (parent `mb-1apq`);
settled decisions D1–D5 captured

## Overview

Users can install and run Metabrowser in either of two independent sequences:

1. **CLI and local web server UI only:** install `metab` via `uv` and browse local
   folders or GitHub repositories directly in any web browser—never needing the native
   macOS app unless they choose to add it later.
2. **Native macOS app first:** download and launch `Metabrowser.app` directly from
   GitHub Releases, and let the app guide them through installing or updating the
   `metab` CLI via `uv` (or handing self-contained setup instructions to their coding
   agent).

Either product can also be installed or upgraded at any time independently of the other.
When an incompatibility arises in either direction—an app build that requires a newer
`metab` CLI, or a newer `metab` CLI that requires a newer macOS app—the user should see
a direct explanation naming which side needs updating and the exact command or download
link to resolve it.

This plan specifies four coordinated changes:

1. **Startup CLI Setup Prompt:** when the macOS app launches and automatic discovery
   finds no usable `metab` CLI (missing, out of date for the app build, or unusable),
   present a non-modal welcome window explaining the requirement, linking to Astral’s
   `uv` documentation and Metabrowser’s setup guide on GitHub, and leading directly to
   **Settings → CLI Setup**.
2. **Five-Tab Settings Window Redesign:** split the overloaded `Setup` tab into
   dedicated, single-purpose tabs with matching SF Symbols: **CLI Setup** (`terminal`),
   **General** (`gearshape`), **Folders** (`folder`), **Plugins**
   (`puzzlepiece.extension`), and **Check Setup** (`stethoscope`). Make Tab 1
   exclusively about CLI setup, with concise `uv` instructions, a copyable
   `uv tool install metabrowser@latest` command, a one-click copyable instruction block
   for coding agents, and **Refresh** to discover the CLI.
3. **Symmetric Bidirectional Compatibility:** pair the existing app-to-CLI minimum
   (`MetabrowserMinimumMetab`) with a symmetric CLI-to-app floor
   (`MINIMUM_MACOS_APP_VERSION`) checked by `metab doctor` and `metab open`, plus
   app-side guidance linking to GitHub Releases whenever a newer CLI is incompatible
   with the running app.
4. **Cohesive Setup Documentation:** update `README.md`, `docs/guide-installation.md`,
   `docs/guide-macos-app.md`, `docs/reference-cli.md`,
   `docs/project/architecture/arch-macos-app.md`, `apps/macos/README.md`, and
   `docs/project/qa/qa-macos-app-hand-checks.md` so both entry flows, the five Settings
   tabs, and independent upgrade behavior read clearly and consistently.

## Goals

- Give first-time macOS app downloaders without `metab`—and returning users whose
  `metab` is older than `MetabRequirement.minimum`—a friendly, non-modal startup prompt
  before opening Settings.
- Dedicate Tab 1 (**CLI Setup**) exclusively to finding, installing, updating, and
  selecting `metab`, with copyable `uv` install commands and a copyable prompt block
  explicitly designed to paste into a coding agent.
- Separate everyday app preferences (**General**) and local app directories
  (**Folders**) from CLI runtime discovery (**CLI Setup**), while keeping **Plugins**
  and **Check Setup** focused and consistent with the Help menu.
- Guarantee that CLI-first, app-first, CLI-upgrade-first, and app-upgrade-first
  sequences all work cleanly, with explicit diagnostics and remedies in both directions
  whenever versions are incompatible.
- Preserve every existing native macOS UI invariant: `SettingsTypography` two-size
  discipline, `.textSelection(.enabled)` on informational prose, `ExternalLink` for all
  external URLs (never bare SwiftUI `Link`), single vertical scroller per Settings pane,
  middle-truncated `PathText`, icon-catalog parity (`icon-catalog.yaml`), and non-modal
  safe shutdown.
- Align `README.md` and user guides so users immediately see they can either install
  just the CLI and web UI or download the macOS app and follow its guided CLI setup.

## Non-Goals

- Bundling Python, `uv`, or a private `metab` executable inside `Metabrowser.app`
  (tracked separately as optional future work in the
  [native macOS app plan](plan-2026-11-10-native-macos-app.md)).
- Automatically executing `curl ... | sh` or `uv tool install` from inside the app
  without user action (unattended shell execution remains separate from guided copyable
  instructions; `mb-34oi`).
- Adding an in-app macOS auto-updater (Sparkle / Homebrew cask distribution remains
  tracked in the publishing and native app plans).
- Renaming **Help → Check Setup…** or altering the `metab doctor --json` schema shape
  that existing app builds read.

## Background

Today’s macOS app (`apps/macos/VERSION` and `MetabRequirement.minimumRelease` in
`apps/macos/Sources/ShellCore/Setup/MetabVersion.swift`) already discovers `metab`,
validates it with `metab --color never --version`, watches `~/.local/bin` (or `uv`’s
reported tool bin directory) for changes, and offers **Refresh** and **Choose metab…**.
However, three friction points hurt first-time and upgrade experiences:

1. **Abrupt first run:** when startup discovery returns `.notFound`, `AppDelegate` jumps
   straight into the Settings window with no introductory explanation of why the window
   opened or how `metab` relates to `uv`.
2. **Overloaded `Setup` tab without install commands:** `SettingsWindow.swift` exposes
   only three tabs (`Setup`, `Plugins`, `Check Setup`). The `Setup` tab (`RuntimePane`)
   mixes runtime discovery, **Folders** (Plugins, Cache, Logs), **Preferences** (session
   restore and external-link previews), and **Places looked** into one long scroll
   view—and `SetupGuideView.swift` shows no `uv` link, no `uv tool install` command, and
   no copyable agent prompt (even though `CopyableCommand` already lives in the same
   file).
3. **One-way compatibility enforcement and docs framing:** the app enforces a minimum
   CLI version (`MetabrowserMinimumMetab`), and `metab doctor` checks that same floor,
   while `metab open` only checks the boolean `MetabrowserOpensURLs` flag rather than a
   minimum compatible app version.
   Meanwhile `README.md` still tells readers to set up the browser CLI before trying the
   Mac app rather than presenting both entry points as first-class starting paths.

## Settled Decisions

- **D1 — Five-tab Settings layout:** divide Settings into **CLI Setup** (`terminal`),
  **General** (`gearshape`), **Folders** (`folder`), **Plugins**
  (`puzzlepiece.extension`), and **Check Setup** (`stethoscope`). Keep **Check Setup**
  named to match **Help → Check Setup…**.
- **D2 — Non-modal startup CLI prompt using “Settings” terminology:** when startup
  discovery finds no usable `metab`, show a standalone non-modal welcome window tailored
  to whether `metab` is missing, out of date, or unusable.
  Refer to **Settings** (matching `Metabrowser > Settings…`). Clicking **Continue**
  opens **Settings → CLI Setup** and closes the prompt; adopting a valid `metab` on disk
  auto-dismisses the prompt.
- **D3 — Single universal CLI install and upgrade command:** display
  `uv tool install metabrowser@latest` in **CLI Setup** (verified against `uv`’s
  `@latest` semantics: installs on a clean machine and upgrades/replaces an older `uv`
  tool install, including one previously pinned to a specific version).
  Keep the optional `--python 3.14+gil 'metabrowser[yaml-accelerator]'` recipe
  documented in `docs/guide-installation.md` for users optimizing large YAML trees.
- **D4 — Symmetric CLI → App compatibility floor:** introduce
  `MINIMUM_MACOS_APP_VERSION` in `src/metabrowser/cli/present.py` checked against
  `CFBundleShortVersionString` by both `metab open` (`app_too_old`) and `metab doctor`
  (warning/problem with a GitHub Releases remedy), paired with app-side GitHub Releases
  guidance when a newer CLI fails validation.
- **D5 — Two-phase delivery:** keep Phase 1 purely inside the native macOS app and its
  icon-catalog/tests boundary, and ship Phase 2 for the symmetric CLI floor, contract
  pins, and cross-product documentation updates.

## Design

### 1. Startup Onboarding Window (`CLISetupPromptWindowController` and `StartupSetupPrompt`)

#### Pure Decision Model (`ShellCore`)

Add `apps/macos/Sources/ShellCore/Setup/StartupSetupPrompt.swift` containing two
AppKit-free, fully unit-tested types:

1. **`StartupSetupPrompt` (`Equatable, Sendable`):** built from
   `(tried: [CandidateOutcome], minimum: String, minimumIsReleased: Bool, home: String)`.
   Classifies the discovery failure into three explicit states:

| Condition | State | Headline | Context Detail |
| --- | --- | --- | --- |
| No candidate executable found (all `.missing` or empty) | `.missing` | `Metabrowser requires the metab CLI` | First-time setup copy explaining `metab` is a Python package installed via `uv`, and Continue opens Settings to guide the one-time setup. |
| At least one `.tooOld(version:)` candidate found | `.outdated(foundVersion:path:shortfall:)` | `Metabrowser requires metab <minimum> or later` | Names the detected older version and path (abbreviated with `~`) and explains Continue opens Settings to guide updating `metab` via `uv`. |
| Only `.untrusted(reason:)` or `.rejected(reason:)` candidates found | `.unavailable(summary:suggestAppUpdate:)` | `Metabrowser could not use the installed metab CLI` | Summarizes why candidates were skipped or rejected; sets `suggestAppUpdate = true` when a candidate was rejected after passing or meeting `minimum`, surfacing the GitHub Releases link alongside Settings. |

Every state exposes deterministic copy fields:
- `windowTitle`: `"Metabrowser CLI Setup"`
- `headline`: state-specific heading above
- `leadText`: primary explanatory paragraph (referencing `uv` and **Settings**)
- `moreHelpText`: `"You can find more setup instructions on GitHub."`
- `primaryActionLabel`: `"Continue"`
- `secondaryActionLabel`: `"Not Now"`
- Links (from `ProjectLinks`): `uvHome` (`https://docs.astral.sh/uv/`),
  `macosSetupGuide`
  (`https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#the-macos-app`),
  and `releases` (`https://github.com/jlevy/metabrowser/releases` when
  `suggestAppUpdate` is true).

Exact default `.missing` prose follows the user’s phrasing while matching the macOS menu
bar’s **Settings** terminology and the native `ExternalLink` convention:

> Metabrowser requires the `metab` CLI installed, which is a Python package you can
> install via uv. Continue to open Settings, which will guide you through this one-time
> process.
> 
> You can find more setup instructions on GitHub.

Directly beneath or alongside the prose sit native `ExternalLink` controls (trailing
`arrow.up.right`, hover underline, pointing-hand cursor, destination tooltip):
- `Learn about uv (docs.astral.sh/uv)` → `ProjectLinks.uvHome`
- `github.com/jlevy/metabrowser` → `ProjectLinks.macosSetupGuide`

2. **`StartupPromptPolicy` (`Equatable, Sendable`):** pure state machine governing when
   the startup prompt opens, defers, or closes—eliminating timing races between
   `LaunchLocationNotice`, async startup discovery, `SetupWatch`, and manual **Refresh**
   clicks:

| Event | Resulting Action |
| --- | --- |
| `launchNoticeWillShow()` | Marks `isLaunchNoticeActive = true`. |
| `launchNoticeDidClose()` | Marks `isLaunchNoticeActive = false`; if a startup `.notFound` prompt was deferred, returns `.showPrompt(prompt)`. |
| `discoveryNotFound(prompt:isSettingsVisible:)` | If `hasHandledStartupPrompt` is already true OR `isSettingsVisible` is true → `.openOrKeepSettings` (never re-pops the welcome window during an in-Settings Refresh). Otherwise marks `hasHandledStartupPrompt = true`; if `isLaunchNoticeActive` → stores pending prompt and returns `.deferUntilLaunchNoticeCloses`; else returns `.showPrompt(prompt)`. |
| `userContinued()` | Marks `isPromptVisible = false`, returns `.closePromptAndOpenCLISetup`. |
| `userDismissed()` | Marks `isPromptVisible = false`, returns `.closePrompt`. |
| `runtimeAdopted()` | Clears pending prompt; if `isPromptVisible`, marks false and returns `.closePrompt` (so installing `metab` in Terminal auto-dismisses the prompt and proceeds directly to session restore or Open Folder). |

#### Native Window (`apps/macos/Sources/Metabrowser/CLISetupPromptWindow.swift`)

- Standard non-modal `NSWindow` (`styleMask = [.titled, .closable]`, centered once,
  fixed width ~500pt, `isReleasedWhenClosed = false`, `hosting.sizingOptions = []` or
  pinned fitting size so content never clips).
- Uses `NSApp.applicationIconImage` (56×56pt) on the leading edge beside the
  `VStack(alignment: .leading)` of headline, body copy, `ExternalLink` row, and bottom
  button bar (**Not Now** with `.cancelAction`, **Continue** with `.borderedProminent`
  and `.defaultAction`).
- Uses only `SettingsTypography` sizes (`NSFont.systemFontSize` and
  `NSFont.smallSystemFontSize`), `.textSelection(.enabled)` on prose, and `ExternalLink`
  for every URL—verified by automated Swift tests.
- Never uses `NSAlert.runModal()` from an async main-actor task, keeping `SetupWatch`,
  external link clicks, and signal-driven quit responsive.

#### `AppDelegate` Wiring

- Wrap `LaunchLocationNotice.showIfNeeded()` in `applicationDidFinishLaunching` with
  `startupPromptPolicy.launchNoticeWillShow()` and
  `startupPromptPolicy.launchNoticeDidClose()` so any `.notFound` discovery that
  completes during the DMG modal presents the prompt cleanly immediately afterward.
- In `finished(_:)` for `(.search(let report), .notFound)`: after
  `await prepareGuide()`, build `StartupSetupPrompt` from `report.tried` and consult
  `startupPromptPolicy` instead of unconditionally calling `showRuntimeSettings()`.
- In `adopted(_:opening:)`: notify `startupPromptPolicy.runtimeAdopted()` and close the
  prompt window if open before restoring the session or opening waiting folders.
- Explicit user requests that need a runtime while none is selected (clicking **Open
  Folder…**, opening a link, **Help → Open Event Log**, **StatusView → CLI Setup…**)
  continue calling `showRuntimeSettings()`, which opens **Settings → CLI Setup**
  directly and closes any open startup prompt so both windows are never stacked.

* * *

### 2. Five-Tab Settings Window Redesign

#### Tab Map, Order, Labels, and Icons (`SettingsWindow.swift` and `icon-catalog.yaml`)

| Index | `SettingsTab` Case | Toolbar Label | SF Symbol | Pane View / File |
| --- | --- | --- | --- | --- |
| `0` | `.cliSetup` | `CLI Setup` | `terminal` | `CLISetupView` (`CLISetupPane.swift`, replacing `RuntimePane.swift`) |
| `1` | `.general` | `General` | `gearshape` | `GeneralSettingsView` (`GeneralPane.swift`, hosting `WindowPreferencesView`) |
| `2` | `.folders` | `Folders` | `folder` | `FoldersSettingsView` (`FoldersPane.swift`, owning Built-in Plugins, Cache, and Logs) |
| `3` | `.plugins` | `Plugins` | `puzzlepiece.extension` | `PluginsView` (`PluginsPane.swift`) |
| `4` | `.checkSetup` | `Check Setup` | `stethoscope` | `CheckSetupView` (`CheckSetupPane.swift`) |

- Every SF Symbol passes `accessibilityDescription: nil` because its visible toolbar
  label names the pane.
- Update `src/metabrowser/data/icons/icon-catalog.yaml` (`table: status-settings-tabs`)
  and regenerate `docs/design-system-icons.md` via `devtools/render_icon_catalog.py` so
  `tests/test_icon_catalog.py` validates all five toolbar icons (`terminal`,
  `gearshape`, `folder`, `puzzlepiece.extension`, `stethoscope`).
- Preserve `SettingsWindowController.initialContentSize` (`760×600`),
  `minimumContentSize` (`600×380`), `toolbarStyle = .preference`, single scroll owner
  per pane, frame stability across tab switches, and `onShow` triggering `runCheckSetup`
  when `.checkSetup` comes on screen.
- Move `plugins.show(model.setup)` observation from `CLISetupView` to
  `FoldersSettingsView` (and keep it on `PluginsView`) so **CLI Setup** never runs
  plugin discovery merely to display CLI installation steps; **Folders** triggers plugin
  discovery lazily when opened to resolve the Built-in Plugins path.

#### Tab 1: `CLI Setup` (`CLISetupPane.swift` and `SetupGuideView.swift`)

Tab 1 contains **nothing but CLI setup, runtime status, and discovery**.

1. **State A — No usable `metab` selected (`model.setup == nil`,
   `model.guide != nil`):**
   - **Heading & discovery status:**
     - Tailored heading: `"Install the metab CLI"` (when missing),
       `"Update metab to <min> or later"` (when outdated), or
       `"Choose or install metab <min> or later"` (when candidates were
       untrusted/rejected).
     - Discovery notices from `guide.notices` (outdated version/path, untrusted Homebrew
       skip reason, prerelease-pending note, or newer-CLI app-update hint with
       `ExternalLink` to `ProjectLinks.releases`).
   - **Step 1 — Install `uv`:**
     - One or two concise sentences explaining that `metab` is a Python package
       installed with `uv`, Astral’s Python tool manager, and linking to Astral’s
       installation page:
       `ExternalLink("Install uv (docs.astral.sh/uv)", destination: ProjectLinks.uvInstallation)`.
     - `CopyableCommand(text: SetupGuide.uvInstallCommand)` showing
       `curl -LsSf https://astral.sh/uv/install.sh | sh`, plus a small secondary note:
       `"Or with Homebrew: brew install uv (then run uv tool update-shell once)."`
   - **Step 2 — Install or update `metab`:**
     - Concise lead sentence:
       `"Install or update the Metabrowser CLI in your terminal:"`
     - `CopyableCommand(text: SetupGuide.metabInstallCommand)` showing:
       ```shell
       uv tool install metabrowser@latest
       ```
   - **Step 3 — Discover the CLI:**
     - Concise lead sentence:
       `"After installing, click Refresh below to discover the CLI—or wait a moment while Metabrowser watches for it automatically. Then you’re all set."`
     - `"Watching for metab in:"` +
       `PathText(path: guide.binDirectory, font: SettingsTypography.bodyNSFont)`.
   - **Coding Agent Handoff Section:**
     - Visually grouped bordered card (matching `ReportTextView`’s subtle
       `RoundedRectangle(cornerRadius: 6)` + `.separatorColor` border) titled
       `"Using a coding agent?"`
     - Helper text suggesting the user copy the complete instructions and paste them
       into their coding agent (such as Claude Code, Codex, or Antigravity) to install
       or update `metab` and verify it automatically.
     - Button: **“Copy Instructions for Agent”** (copies
       `guide.agentInstructions(app: appIdentity)` to `NSPasteboard.general`, briefly
       toggling label/feedback to `"Copied"` via a cancellable task).
   - **Primary Action Row:**
     - **Refresh** (`.borderedProminent` while `model.setup == nil`, disabled while
       `model.isSearching`)
     - **Choose metab…**
     - `ExternalLink("Full installation and troubleshooting guide on GitHub", destination: ProjectLinks.macosSetupGuide)`
   - **Places looked:** shown below a divider when `!model.tried.isEmpty`, using
     `PathText` and `CLISetupView.describe(_:)` inside the pane’s single vertical
     `ScrollView`.

2. **State B — Searching / checking / preparing
   (`model.setup == nil && model.guide == nil`):**
   - Renders `RuntimeActivity` progress spinner and status text
     (`Looking for the metab command-line tool…`, `Checking the chosen metab…`,
     `Checking where metab is installed…`, or idle prompt) plus **Refresh** and **Choose
     metab…**.

3. **State C — Usable `metab` selected (`let setup = model.setup`):**
   - **Connected CLI Summary Grid:** `Version` (`metab <version>`), `Path` (`PathText`),
     `Found` (`setup.runtime.source.label`), `git` (`PathText` or `not found`), and `gh`
     (`PathText` or missing hint).
   - Optional `model.notice` (e.g., chosen-file restart reminder or trust advisory).
   - **Action Row:** **Refresh** (standard button style) and **Choose metab…**.
   - **Inline Install or Upgrade section:** shown directly below a divider when
     connected (no disclosure chevron), revealing the `uv` link,
     `uv tool install metabrowser@latest` copyable command, and the visible selectable
     agent instructions box with its fixed-width **Copy Instructions for Agent** button.
   - `ExternalLink("Full installation and troubleshooting guide on GitHub", destination: ProjectLinks.macosSetupGuide)`.
   - **Places looked** section when `!model.tried.isEmpty`.

#### Agent-Ready Copyable Instructions (`SetupGuide.agentInstructions(app:)`)

Pure `ShellCore` formatter on `SetupGuide` (also usable from the healthy disclosure via
a static helper
`SetupGuide.agentInstructions(app:currentSetup:tried:binDirectory:home:minimumIsReleased:)`):

- Plain text / clean Markdown, control-character sanitized through `DoctorRun.display`
  so invisible characters in local paths never smuggle terminal escapes.
- Includes:
  1. Goal sentence: *“Install or upgrade the Metabrowser CLI (`metab`) for the
     Metabrowser macOS app (<appVersion>), which requires `metab` <minimum> or later.”*
  2. Current status observed by the app (missing, outdated candidate with path/version,
     untrusted skip reason, or currently connected version when upgrading).
  3. Step 1: check `command -v uv`; if missing, install `uv` following
     `https://docs.astral.sh/uv/getting-started/installation/`
     (`curl -LsSf https://astral.sh/uv/install.sh | sh` or `brew install uv` followed by
     `uv tool update-shell`).
  4. Step 2: run `uv tool install metabrowser@latest` (and when `!minimumIsReleased`,
     explicitly notes the required version is pending on PyPI and instructs using a
     source checkout’s `.venv/bin/metab` via **Choose metab…**).
  5. Step 3: verify with `metab --version` (confirming `>= <minimum>`) and
     `metab doctor`.
  6. Step 4: tell the user to click **Refresh** in **Metabrowser → Settings → CLI
     Setup** (noting the app watches `<binDirectory>` automatically too).
  7. Reference link:
     `https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#the-macos-app`.

#### Tab 2 (`General`), Tab 3 (`Folders`), Tab 4 (`Plugins`), Tab 5 (`Check Setup`)

- **Tab 2 — `General` (`GeneralPane.swift`):**
  - Clean scroll-owned pane hosting `WindowPreferencesView` under a **Windows & Links**
    (or **Startup & Links**) section heading:
    - Toggle: `"Reopen the last session's folders when Metabrowser opens"`
      (`@AppStorage(WindowPreferences.restoreKey)`)
    - Toggle: `"External URL clicks open as preview popover"`
      (`@AppStorage(WindowPreferences.externalLinkPreviewKey)`)
  - Concise secondary helper lines beneath each toggle (matching
    `SettingsTypography.small` and `.textSelection(.enabled)` while keeping toggles
    `.textSelection(.disabled)`).
- **Tab 3 — `Folders` (`FoldersPane.swift`):**
  - Owns the **Folders** grid previously embedded inside `RuntimePane.swift`:
    - **Plugins** (built-in plugins directory derived from `PluginListModel`, with
      `locating` / `noRuntime` / `unavailable` states and `Open` button)
    - **Cache** (`folders.cacheDirectory`, `Open` button)
    - **Logs** (`folders.logsDirectory`, `Open` button)
  - Retains the secondary note pointing to `metab` or an agent for cache inspection and
    cleanup, and observes `model.setup` on appear/change so `plugins.show(model.setup)`
    resolves the Built-in Plugins directory without blocking **CLI Setup**.
- **Tab 4 — `Plugins` (`PluginsPane.swift`):**
  - Unchanged behavior; update no-runtime copy from `"Settings > Setup"` to
    `"Settings > CLI Setup"`.
- **Tab 5 — `Check Setup` (`CheckSetupPane.swift`):**
  - Unchanged behavior; update `openSetup` button label and no-runtime recovery report
    wording from `"Open Setup"` to `"Open CLI Setup"` (still jumping to `.cliSetup`).

#### Cross-Surface Copy Updates for Renamed Tab 1

Update every remaining UI string referencing `Settings > Setup` / `Open Setup`:
- `apps/macos/Sources/Metabrowser/PluginsPane.swift`
- `apps/macos/Sources/Metabrowser/CheckSetupPane.swift`
- `apps/macos/Sources/Metabrowser/StatusView.swift` (`Open CLI Setup…` / `CLI Setup…`)
- `apps/macos/Sources/Metabrowser/AppDelegate.swift` (`openAppFile` alert)
- `apps/macos/Sources/ShellCore/Folders/GitHubFailure.swift`
  (`Refresh in Settings > CLI Setup`)

#### `CopyableCommand` Enhancement

Keep `CopyableCommand` in `SetupGuideView.swift` (still shared with `StatusView.swift`),
refining it to:
- Match `SettingsTypography` (`NSFont.systemFontSize` or `NSFont.smallSystemFontSize`
  monospaced—never drifting outside the two allowed Settings font sizes).
- Provide subtle visual feedback (`"Copied"` briefly on click, resetting automatically)
  while keeping the immediate `NSPasteboard.general` write synchronous for tests.

* * *

### 3. Bidirectional Compatibility Matrix (CLI ↔ macOS App)

Both products evolve on independent release schedules (`v*` on PyPI vs `macos-v*` on
GitHub Releases). Every pairing and upgrade sequence has a defined detection path and
user-facing recovery action:

| Sequence / Pairing | Detector | User Experience & Recovery |
| --- | --- | --- |
| **CLI-only (no macOS app)** | `metab` runs standalone | `metab serve` / `metab open` serve in the user’s web browser; `metab doctor` reports no app installed as informational (`open_in` default `auto` uses browser). |
| **App-first (no `metab` CLI)** | App `RuntimeDiscovery` returns `.missing` | Startup prompt explains `metab` + `uv` → **Continue** opens **Settings → CLI Setup** → copy `uv tool install metabrowser@latest` (or copy agent instructions) → **Refresh** (or `SetupWatch` auto-detects). |
| **App upgraded before CLI (`cli < app.minimumMetab`)** | App `Runtime.isCurrent` + `RuntimeDiscovery` (`.tooOld`), AND `metab doctor` (`Info.plist:MetabrowserMinimumMetab`) | App shows Startup prompt tailored to the outdated version → **Continue** opens **Settings → CLI Setup** with `uv tool install metabrowser@latest` + **Refresh**. Running `metab doctor` in Terminal flags the same shortfall and prints the upgrade command. |
| **CLI upgraded before App — compatible (`cli >= app.minimumMetab`, `app >= cli.minimumApp`)** | App `SetupWatch` fingerprint change + `RuntimeDiscovery.validate` | If app is running, `SetupWatch` rechecks, adopts the newer `metab`, and presents `offerRestart` sheet (`Restart Servers` / `Not Now`). If app launches later, it rechecks silently and restores windows. |
| **CLI upgraded before App — incompatible (`app < cli.minimumApp` or missing `MetabrowserOpensURLs`)** | CLI `metab open` (`present.py`) and `metab doctor` (`doctor.py`) checking `CFBundleShortVersionString` against `MINIMUM_MACOS_APP_VERSION`; App `SetupGuide` fallback if a newer CLI fails validation | `metab open` refuses handoff to the outdated app with code `app_too_old` (falling back cleanly to the browser when `open_in = auto`, or printing the GitHub Releases upgrade URL when `open_in = app`). `metab doctor` (including inside the app’s **Check Setup** tab) reports a structured warning/problem row naming both versions and linking directly to `https://github.com/jlevy/metabrowser/releases`. App **CLI Setup** also links to GitHub Releases if a candidate `>= minimum` fails validation. |
| **Untrusted CLI path (e.g., group-writable Homebrew prefix)** | App `ExecutableTrust.refusal` | Startup prompt and **CLI Setup** explain why automatic discovery skipped the path, offer `uv tool install metabrowser@latest` (which installs into user-owned `~/.local/bin`), or let the user explicitly pick it via **Choose metab…**. |

#### Symmetric CLI → App Floor Details (`present.py`, `doctor.py`, and Pins)

1. **`src/metabrowser/cli/present.py`:**
   - Add `MINIMUM_MACOS_APP_VERSION: Final = "0.2.0"` (the oldest macOS app version
     compatible with the current CLI handoff and app contract; bumped only on breaking
     CLI-to-app contract changes).
   - Add `"app_too_old"` to `AppRefusalCode` and `DELIVERY_EXIT_CODES` (mapped to
     `PRESENT_NO_APP_EXIT_CODE`, matching `app_not_marked` so `open_in = auto` falls
     back gracefully to the web browser while reporting
     `fallback.code = "app_too_old"`).
   - In `_app_refusal(bundle, bundle_id)`: after verifying `CFBundleName` and
     `MetabrowserOpensURLs`, read `CFBundleShortVersionString` (parseable dotted numeric
     release via shared `meets_release`). If absent, unparseable, or below
     `MINIMUM_MACOS_APP_VERSION`, return `("app_too_old", ...)` naming the found
     version, `MINIMUM_MACOS_APP_VERSION`, and
     `https://github.com/jlevy/metabrowser/releases`.
   - Include `"app_version": app_version` in `doctor_open_in`’s `app` payload when
     available so `metab doctor --json` surfaces it cleanly.
2. **`src/metabrowser/cli/doctor.py`:**
   - In `metab_check`: when `app_path` is known (from `METABROWSER_DOCTOR_APP` or
     `open_in`), read `CFBundleShortVersionString` alongside `MetabrowserMinimumMetab`.
   - If the app’s version is below `MINIMUM_MACOS_APP_VERSION`, surface a clear warning
     (naming found app version, required app version, and running `metab` version) with
     a structured `Remedy` linking to `https://github.com/jlevy/metabrowser/releases`.
   - Keep `METAB_UPGRADE_COMMANDS` aligned where appropriate (preserving existing
     `metab doctor` goldens unless intentionally updated together).
3. **`tests/test_macos_app_pins.py` and `tests/test_user_guide_values.py`:**
   - Add a pin asserting `MINIMUM_MACOS_APP_VERSION <= apps/macos/VERSION` (so a CLI
     bump cannot accidentally lock out the app in the same checkout).
   - Document `app_too_old` in `docs/reference-cli.md` alongside existing delivery
     refusal codes so `tests/test_user_guide_values.py` passes.

* * *

### 4. Project Links (`ProjectLinks.swift`)

Keep existing properties intact so `AppContractTests` and `DoctorReportTests` remain
stable, and add the new destinations verified by `ProjectLinksTests` and
`tests/test_docs_discipline.py`:

| Property | URL | Where Used |
| --- | --- | --- |
| `ProjectLinks.repository` *(existing)* | `https://github.com/jlevy/metabrowser` | Title bar mark, About panel |
| `ProjectLinks.installationGuide` *(existing)* | `https://github.com/jlevy/metabrowser#installation` | Doctor contract / fallback links |
| `ProjectLinks.setupHelp` *(existing)* | `https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#diagnose-your-setup` | Check Setup pane |
| `ProjectLinks.uvHome` *(new)* | `https://docs.astral.sh/uv/` | Startup CLI Setup prompt |
| `ProjectLinks.uvInstallation` *(new)* | `https://docs.astral.sh/uv/getting-started/installation/` | CLI Setup tab Step 1 & agent instructions |
| `ProjectLinks.macosSetupGuide` *(new)* | `https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#the-macos-app` | Startup prompt, CLI Setup tab, agent instructions |
| `ProjectLinks.releases` *(new)* | `https://github.com/jlevy/metabrowser/releases` | App-update guidance for newer incompatible CLI |

* * *

### 5. Documentation Updates

Update user-facing and maintainer docs so both installation sequences and the five-tab
Settings layout are first-class everywhere:

1. **`README.md`:**
   - In **Quick Start** and **Installation**, clearly present both paths side by side:
     - **CLI and web browser UI:** run immediately with `uvx metabrowser@latest serve .`
       or install permanently with `uv tool install metabrowser@latest`.
     - **Native macOS app:** download `Metabrowser.app` from GitHub Releases and open
       it—if `metab` is missing or older than the app requires, the app guides you
       through installing or updating it via `uv` (or copying setup instructions for
       your coding agent).
   - Remove the outdated sentence instructing users to set up the browser CLI before
     trying the Mac app.
2. **`docs/guide-installation.md`:**
   - Lead **Install metab** with `uv tool install metabrowser@latest` as the standard
     install and upgrade command, followed by the optional
     `uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]'` recipe for
     large YAML collections.
   - Update **The macOS App** to describe the streamlined app-first flow (open app →
     startup CLI prompt → **Settings → CLI Setup** → install/copy for agent →
     **Refresh** or auto-detect) alongside CLI-first auto-discovery.
   - Add an **Independent Updates and Compatibility** subsection explaining that `metab`
     and `Metabrowser.app` can be updated in either order, and how the app’s startup
     prompt, **Settings → CLI Setup**, **Help → Check Setup…**, `metab doctor`, and
     `metab open` report incompatibilities in either direction.
   - Keep `test_cli_release_docs_keep_the_preview_runtime_guidance_conditional`
     (`tests/test_user_guide_values.py`) green (preserving or explicitly updating the
     pinned conditional wording).
3. **`docs/guide-macos-app.md`:**
   - Document the Startup CLI Setup prompt and all five Settings tabs (**CLI Setup**,
     **General**, **Folders**, **Plugins**, **Check Setup**), updating every
     `Settings > Setup` / `Settings → Setup` reference (`Windows`, `The Last Session`,
     `Settings`, `Choosing a metab`, `Opening GitHub Links`,
     `What the App Shows Without a Usable metab`).
4. **`docs/reference-cli.md`:**
   - Add `app_too_old` to the `metab open` delivery codes table.
5. **`docs/project/architecture/arch-macos-app.md`**, **`apps/macos/README.md`**, and
   **`docs/project/qa/qa-macos-app-hand-checks.md`:**
   - Update module inventory (`StartupSetupPrompt`, `CLISetupPromptWindow`, five
     Settings panes), tab names, and manual hand-check procedures.

## Implementation Plan

Two phases keep review units clean: Phase 1 delivers the native macOS onboarding and
five-tab Settings redesign; Phase 2 adds the symmetric CLI → App compatibility floor and
updates all cross-product installation and user docs.

### Phase 1: Startup CLI Prompt, Five-Tab Settings Redesign, and Guided CLI Setup (macOS App)

- [x] Add `ProjectLinks.uvHome`, `uvInstallation`, `macosSetupGuide`, and `releases` in
  `apps/macos/Sources/ShellCore/App/ProjectLinks.swift` and cover them in
  `TitleBarMarkTests.swift`.
- [x] Add `StartupSetupPrompt` and `StartupPromptPolicy` in
  `apps/macos/Sources/ShellCore/Setup/StartupSetupPrompt.swift`, and extend
  `SetupGuide.swift` with `uvInstallCommand`, `metabInstallCommand`
  (`uv tool install metabrowser@latest`), and `agentInstructions(...)` (control-char
  safe via `DoctorRun.display`), with unit tests in `SetupGuideTests.swift` and new
  `StartupSetupPromptTests.swift`.
- [x] Build `CLISetupPromptWindowController` (`CLISetupPromptWindow.swift`) using
  `ExternalLink`, `SettingsTypography`, and `.textSelection(.enabled)`, and wire
  `StartupPromptPolicy` into `AppDelegate.swift` (serializing after
  `LaunchLocationNotice`, opening `.cliSetup` on Continue, never re-popping on
  in-Settings Refresh, and auto-dismissing when `adopted(_:opening:)` fires).
- [x] Refactor `SettingsWindow.swift` to the five `SettingsTab` cases (`.cliSetup` /
  `terminal`, `.general` / `gearshape`, `.folders` / `folder`, `.plugins` /
  `puzzlepiece.extension`, `.checkSetup` / `stethoscope`), splitting `RuntimePane.swift`
  into `CLISetupPane.swift`, `GeneralPane.swift`, and `FoldersPane.swift`.
- [x] Upgrade `SetupGuideView.swift` (`CLISetupView` + `CopyableCommand`) with the
  guided `uv` explanation, Astral link, copyable `uv tool install metabrowser@latest`,
  visible selectable **Using a coding agent?** box with fixed-width **Copy Instructions
  for Agent** button, **Refresh** prominence when no runtime is selected, unified
  legible body typography (`NSFont.systemFontSize`), and inline install/upgrade
  instructions when already connected.
- [x] Update remaining `"Settings > Setup"` / `"Open Setup"` UI strings across
  `PluginsPane.swift`, `CheckSetupPane.swift`, `StatusView.swift`, `AppDelegate.swift`,
  and `GitHubFailure.swift`.
- [x] Update `src/metabrowser/data/icons/icon-catalog.yaml` (`status-settings-tabs`) and
  regenerate `docs/design-system-icons.md` via `devtools/render_icon_catalog.py`.
- [x] Update and expand `SettingsWindowTests.swift` (5 tabs, icons/labels, typography
  invariant across all 5 tabs + startup prompt, `ExternalLink` invariant, path
  truncation across `CLI Setup` / `Folders` / `Check Setup`, clipboard copy for command
  and agent instructions, startup prompt lifecycle) and update
  `apps/macos/scripts/check-setup-flows.sh`.
- [x] Add a native changelog fragment in `apps/macos/changelog.d/`.

### Phase 2: Symmetric CLI → App Compatibility Floor and Setup Documentation Overhaul

- [x] Add `MINIMUM_MACOS_APP_VERSION` and `app_too_old` refusal handling in
  `src/metabrowser/cli/present.py` (`_app_refusal`, `AppRefusalCode`,
  `DELIVERY_EXIT_CODES`, `doctor_open_in`), plus `CFBundleShortVersionString` checking
  and GitHub Releases remedy in `src/metabrowser/cli/doctor.py` (`metab_check`).
- [x] Add unit, golden, and pin tests in `tests/test_present.py`,
  `tests/test_doctor.py`, `tests/test_macos_app_pins.py`, and
  `tests/test_user_guide_values.py` (refreshing affected CLI goldens if needed, and
  verifying `devtools/check_app_contract.py` and `devtools/check_parity.py`).
- [x] Update `README.md`, `docs/guide-installation.md`, `docs/guide-macos-app.md`,
  `docs/reference-cli.md`, `docs/project/architecture/arch-macos-app.md`,
  `apps/macos/README.md`, and `docs/project/qa/qa-macos-app-hand-checks.md` for the two
  entry flows, five Settings tabs, `uv tool install metabrowser@latest`, and
  bidirectional compatibility.
- [x] Add a CLI changelog fragment in `changelog.d/`.
- [x] Run `make format`, `make verify`, and `make macos-test` (including live
  `LiveMetabTests`) to green.
- [ ] Run manual `apps/macos/scripts/check-setup-flows.sh` human visual walkthrough on
  `no-metab`, `old-metab`, and `disk-image`.

## Testing Strategy

### Automated macOS Shell and UI Tests (`make macos-test`)

- **Pure `ShellCore` tests:**
  - `StartupSetupPromptTests`: verifies `.missing`, `.outdated` (including version below
    minimum and `flagShortfall`), and `.unavailable` (untrusted Homebrew, rejected
    candidate, newer-CLI app-update hint) classification and copy.
  - `StartupPromptPolicyTests`: verifies `LaunchLocationNotice` serialization, single
    startup presentation, suppression while Settings is open (in-Settings Refresh),
    Continue → `.cliSetup`, and automatic dismissal on `runtimeAdopted()`.
  - `SetupGuideTests`: verifies `uvInstallCommand`, `metabInstallCommand`, and
    `agentInstructions(...)` content, control-character sanitization, and prerelease
    pending notice.
  - `ProjectLinksTests` (`TitleBarMarkTests.swift`): verifies every new `ProjectLinks`
    URL parses and matches its expected destination.
- **Live AppKit / SwiftUI window tests (`SettingsWindowTests.swift`):**
  - Verifies all five toolbar tabs in order (`CLI Setup`, `General`, `Folders`,
    `Plugins`, `Check Setup`), window title sync, and user-resized frame preservation.
  - Verifies `renderedSettingsTextUsesOnlyBodyAndSmallPlainTextSizes` across all five
    tabs and the startup onboarding window.
  - Verifies `nativeExternalLinksUseSharedExternalLinkPrimitiveWithArrowAndTooltip`
    across `CLISetupView` and `CLISetupPromptWindow` (and zero bare SwiftUI `Link` calls
    across `Sources/Metabrowser/`).
  - Verifies `pathsStayOnOneLineAndCopyInFullAtTheMinimumSize` across `CLI Setup`,
    `Folders`, and `Check Setup`.
  - Verifies clicking **Copy** on `uv tool install metabrowser@latest` and **Copy
    Instructions for Agent** writes the exact expected strings to the pasteboard.
  - Verifies `FoldersSettingsView` handles `locating`, `directory`, `noRuntime`, and
    `unavailable` Built-in Plugins states without triggering discovery while on
    `CLI Setup`.

### Automated Python, Contract, Icon, and Docs Gates (`make verify`)

- `tests/test_present.py` & `tests/test_doctor.py`: verify `app_too_old` refusal,
  `open_in = auto` browser fallback with `fallback.code = "app_too_old"`,
  `open_in = app` exit code and message, and `metab doctor` warning/remedy for older app
  bundles.
- `tests/test_macos_app_pins.py`: verifies
  `MINIMUM_MACOS_APP_VERSION <= apps/macos/VERSION` and existing `MetabVersion.swift` /
  `Info.plist` pins.
- `tests/test_icon_catalog.py`: verifies all five Settings tab SF Symbols in
  `icon-catalog.yaml` and generated `docs/design-system-icons.md`.
- `tests/test_docs_discipline.py` & `tests/test_user_guide_values.py`: verify every new
  `blob/main/...#anchor` URL in Swift and Markdown resolves, no tracker IDs leak into
  user guides, and all pinned CLI/app doc values match code.
- `devtools/check_app_contract.py` & `devtools/check_parity.py`: verify app contract
  files and CLI/UI parity remain green.

### Manual Verification (`apps/macos/scripts/check-setup-flows.sh`)

Run all three isolated scenarios against a freshly built `make macos-app`:
1. `no-metab`: confirm startup prompt appears, links open in browser, **Continue** opens
   **Settings → CLI Setup**, agent instructions copy cleanly, symlinking `metab`
   auto-discovers (and **Refresh** discovers immediately), and all five tabs render
   cleanly.
2. `old-metab`: confirm startup prompt names `0.12.0` as outdated, **Continue** opens
   **CLI Setup** with upgrade instructions, replacing with current `metab` recovers, and
   subsequent upgrade triggers the server restart offer.
3. `disk-image`: confirm `LaunchLocationNotice` appears first without overlapping the
   startup CLI prompt, and once dismissed, the startup CLI prompt appears cleanly when
   no usable `metab` is present.

## Rollout Plan

1. Land Phase 1 and Phase 2 on `main` (either as one cohesive PR or a two-PR stack
   following `tbd shortcut stacked-prs`), with `make verify` and `make macos-test` green
   in CI.
2. Ship the CLI release (`v*`) first if Phase 2’s `MINIMUM_MACOS_APP_VERSION` /
   `app_too_old` changes are part of the next CLI release, then qualify and cut the
   matching macOS app release (`macos-v*`) following
   [Choosing a Version](../../../dev-publishing.md#choosing-a-version) and the
   [macOS release runbook](../../../../apps/macos/README.md#each-release).

## Open Questions

None blocking implementation; decisions D1–D5 are settled.
One minor copy polish item to confirm during visual review of the built app: whether the
**CLI Setup** tab’s agent card should keep `"Copy Instructions for Agent"` alongside
**Refresh** / **Choose metab…** or live inside its own subtle bordered card directly
below Step 3 (currently specified as its own card so the primary action row stays
uncluttered).

## References

- [Native macOS app plan](plan-2026-11-10-native-macos-app.md)
- [Setup, Doctor, and Agent Troubleshooting (done)](../done/plan-2026-11-30-setup-doctor-and-agent-troubleshooting.md)
- [Native macOS App Architecture](../../architecture/arch-macos-app.md#modules)
- [The App’s Contract with metab](../../architecture/arch-app-contract.md)
- [The macOS App User Guide](../../../guide-macos-app.md#settings)
- [Installation Guide](../../../guide-installation.md#the-macos-app)
- [Design System — Native macOS App](../../../design-system.md#native-macos-app)
- [Design System — Icon Catalog](../../../design-system-icons.md)
- [Publishing — Choosing a Version](../../../dev-publishing.md#choosing-a-version)
- [macOS App Hand Checks](../../qa/qa-macos-app-hand-checks.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
