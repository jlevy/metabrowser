---
title: Three-Part CLI, GitHub CLI, and Agent Setup with Unified Doctor Guidance
description: Plan for aligning Metabrowser onboarding, macOS Settings > CLI Setup, Doctor diagnostics, web UI GitHub setup states, docs, and metabrowser.dev around three clear setup parts (metab CLI, optional gh CLI, and Agent Skill) with end-to-end tests across all failure states.
date: 2027-01-02
status: Approved
---
# Feature: Three-Part CLI, GitHub CLI, and Agent Setup with Unified Doctor Guidance

**Date:** 2027-01-02 (last updated 2027-01-02)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Approved

## Overview

When a user downloads `Metabrowser.app` or runs `metab` for the first time, setup should
follow one simple, consistent three-part model across the native macOS app, the CLI and
web UI, the documentation, and `metabrowser.dev`:

1. **CLI setup for `metab` (required for the macOS app):** Install or upgrade `metab`
   with `uv`. Browsing local folders and Git history works immediately once `metab` is
   available.
2. **CLI setup for `gh` (optional for local files, required for GitHub features):**
   Local file browsing and local Git history stay graceful and unaffected without `gh`.
   GitHub pull requests, issues, private repositories, and cloud mirrors require GitHub
   CLI (`gh` at `GH_MINIMUM` in `src/metabrowser/builtin_plugins/github/gh_status.py`)
   installed and signed in via `gh auth login --hostname github.com`.
3. **Agent and skill setup (optional):** Install the bundled Agent Skill with
   `metab skill install --global` (or copy agent setup instructions) so coding agents
   can inspect workspaces and open targets in Metabrowser.

Every onboarding surface and setup-failure screen in `Metabrowser.app` points users to
**Settings -> CLI Setup (`⌘,`)** to view and fix all three items at a glance, and links
directly to **Check Setup** (`metab doctor`) whenever deeper diagnostics are needed.

## Goals

- Present all three setup parts (`metab`, `gh`, and Agent Skill) with live status and
  copyable remedies on **Settings -> CLI Setup** in `Metabrowser.app`, reusing the
  existing `metab doctor --json` contract without breaking
  `apps/macos/metab-contract.toml`.
- Handle all three `gh` failure states (`gh_missing`, `gh_too_old`, and `not_logged_in`,
  plus `missing_scope` and refused `GH_TOKEN`/`GITHUB_TOKEN`) and all `metab` states
  (missing with or without `uv`, below minimum, outdated, untrusted, or broken) cleanly
  across CLI, web UI, and macOS app.
- Keep local folder and local Git browsing completely calm and graceful without `gh` (no
  alarming `Degraded` cloud badge when optional `gh` is simply unconfigured).
- Make the Doctor workflow (`metab doctor` and macOS **Check Setup**) reachable from
  `CLI Setup`, runtime failure views, and Welcome, and ensure **Run Doctor Again**
  re-resolves tool paths so newly installed `gh` is detected immediately.
- Align `metabrowser.dev`, `README.md`, `docs/guide-installation.md`,
  `docs/guide-macos-app.md`, and `docs/guide-working-with-agents.md` around the same
  three-part summary and Doctor workflow.
- Test every combination end to end across Python, DOM/Chrome, and native Swift/AppKit
  suites.

## Non-Goals

- Adding a standalone web-only `/doctor` UI route; browser-only CLI users get enriched
  GitHub setup notices via the existing `POST /api/plugin/github/status` route plus
  `metab doctor` guidance.
- Replacing `uv` or `gh` with custom credential brokers or bundled third-party binaries.
- Introducing breaking changes to `apps/macos/metab-contract.toml`.

## Background

An end-to-end audit across `src/metabrowser/`, `apps/macos/`, `website/`, and `docs/`
exposed concrete gaps across the `gh` and `metab` lifecycle:

- **macOS `GitHubFailure` gaps:** `GitHubFailure.kinds`
  (`apps/macos/Sources/ShellCore/Folders/GitHubFailure.swift`) omits `"gh_too_old"`, so
  opening an uncached pull request URL with an older `gh` drops to a generic server
  failure screen. Private-repository clone failures with an older `gh` also misclassify
  as `.notFound` and show `gh auth login` instead of an upgrade command.
- **macOS `CLI Setup` and `Check Setup` gaps:** `CLISetupPane` shows only a bare path
  for `gh` (indistinguishable when outdated or signed out), hides `gh` when `metab` is
  missing, omits `metab skill` status, and ignores `uv` presence from
  `UvToolDirectory.survey`. `Run Doctor Again` in `AppDelegate.runCheckSetup` reuses
  stale `setup.tools` directories and misses a newly installed `gh`. `Check Setup` is
  not linked from `CLI Setup`, `StatusView` failure screens, or `Welcome`.
- **Web UI `gh` state gaps:** `gh_too_old` is missing from `SIGNED_OUT_OUTCOMES`
  (`activity-model.js`), `TERMINAL_ABSENT_OUTCOMES` (`issue-page.js`), and
  `failureNoticeForOutcome` (`pull-commits-view.js`). `issues-panel.js` sets
  `canRefresh: false` on `not_logged_in` (hiding Retry), omits `connection.outcome`, and
  does not register a health provider.
  Meanwhile `pulls-panel.js` and `provider.py` mark local checkouts `Degraded` when
  optional `gh` is unconfigured.
  `POST /api/plugin/github/status` is already implemented on the server but never called
  by production browser code.
- **Docs and website gaps:** `metabrowser.dev` and `README.md` do not lay out the
  three-part setup summary or local-only-vs-GitHub distinction upfront, and `README.md`
  has minor `uv tool install` command drift relative to `docs/guide-installation.md` and
  `SetupGuide.swift`.

## Design

### Approach

Use `metab doctor --json` (already pinned in `apps/macos/metab-contract.toml`) as the
single source of truth for `metab`, `gh`, and `skill` health:

1. **CLI and Doctor (`src/metabrowser/`):**
   - Emit a calm `info` check row (`id = "skill"`, `state = "info"`) from
     `skill_check()` in `src/metabrowser/cli/doctor.py` when no managed skill is
     installed, with remedy `metab skill install --global`. Because `info` rows are
     excluded from `DoctorReport.attentionRows`, this creates no false warnings in Check
     Setup while giving both CLI and macOS app live four-state skill visibility (`ok`,
     `outdated`, `modified`, `info`/not installed) with zero extra subprocesses.
   - In `src/metabrowser/builtin_plugins/github/gh_status.py`, add a copyable
     `brew install gh` command on macOS for `gh_missing` (alongside
     `https://cli.github.com/`) and state directly on the `GitHub CLI` Doctor output
     that local folder and Git browsing work without `gh`.
   - In `src/metabrowser/builtin_plugins/github/gh.py`, classify `unknown flag` errors
     in `_failure_without_response()` as `gh_too_old` rather than generic `gh_failed`.
   - In `src/metabrowser/builtin_plugins/github/provider.py`, append a concise
     `metab doctor` hint to blocking `GithubSignInRequiredError` and private-clone
     credential hints, and treat unconfigured optional `gh` on local checkouts as a calm
     non-outage state instead of `Degraded`.
2. **Web UI (`src/metabrowser/static/` and `builtin_plugins/`):**
   - Fix all four `gh` state bugs in `activity-model.js`, `issue-page.js`,
     `pull-commits-view.js`, and `issues-panel.js`.
   - Enrich GitHub setup notices with `POST /api/plugin/github/status` so browser users
     see exact `gh` version vs.
     minimum, upgrade commands, refused `GH_TOKEN`/ `GITHUB_TOKEN` fixes,
     `missing_scope` fixes, calm reassurance that local files and Git still work without
     `gh`, and a `metab doctor` guidance hint.
   - Keep the header Cloud Status badge calm on local checkouts when `gh` is merely
     unconfigured (reserve `Degraded` and `Offline` for actual network or server
     failures).
3. **Native macOS App (`apps/macos/`):**
   - Redesign **Settings -> CLI Setup** (`CLISetupPane.swift`, `SetupGuideView.swift`,
     `SetupGuide.swift`) around the three numbered sections (**1. `metab` CLI**, **2.
     GitHub CLI (`gh`)**, **3. Agent & Skill Setup**) backed by shared `CheckSetupModel`
     (`metab doctor --json`), with graceful fallback to `setup.tools.gh` while Doctor
     runs or before `metab` is installed.
   - Detect `uv` presence via `UvToolDirectory.survey` so missing-`metab` guidance skips
     or marks `uv` as ready when already installed.
   - Wire `openCheckSetup: () -> Void` across `SettingsWindow.swift`, `CLISetupPane`,
     `StatusView` (`FailureView`), and `StartupSetupPrompt` / `CLISetupPromptView` so
     users can jump directly to **CLI Setup (`⌘,`)** or **Check Setup (Doctor)** from
     every onboarding and error surface.
   - Fix `GitHubFailure.swift` to handle `"gh_too_old"` (`.gitHubCLITooOld`) and private
     clone `"update GitHub CLI (gh)"` hints, and pin the real
     `GithubSignInRequiredError` strings in `tests/test_macos_app_pins.py`.
   - Fix `AppDelegate.runCheckSetup` to re-resolve `RuntimeDiscovery.resolveTools` on
     every **Run Doctor Again** click, and update `ProjectLinks.setupHelp` to point to
     `https://metabrowser.dev/docs/installation.html#diagnose-your-setup`.
4. **Website and Documentation (`website/`, `README.md`, `docs/`):**
   - Present the exact three-part setup summary (`metab`, optional `gh` with graceful
     local browsing, Agent Skill, and `metab doctor` / **Help -> Check Setup…**) in the
     front summary of `metabrowser.dev`, `README.md`, `docs/guide-installation.md`,
     `docs/guide-macos-app.md`, and `docs/guide-working-with-agents.md`.
   - Reconcile `README.md`’s `uv tool install` command with `docs/guide-installation.md`
     and `SetupGuide.swift`.

### Components

- `src/metabrowser/cli/doctor.py`
- `src/metabrowser/builtin_plugins/github/{gh.py,gh_status.py,provider.py,issues-panel.js,pulls-panel.js,issue-page.js,pull-commits-view.js}`
- `src/metabrowser/builtin_plugins/folder/activity-model.js`
- `src/metabrowser/static/plugin-sdk-views.js`
- `apps/macos/Sources/ShellCore/Setup/{SetupGuide.swift,StartupSetupPrompt.swift,DoctorReport.swift,ProjectLinks.swift}`
- `apps/macos/Sources/ShellCore/Folders/GitHubFailure.swift`
- `apps/macos/Sources/Metabrowser/{SettingsWindow.swift,CLISetupPane.swift,SetupGuideView.swift,CheckSetupPane.swift,CLISetupPromptWindow.swift,StatusView.swift,FolderPage.swift,AppDelegate.swift}`
- `website/{template.html,index.md,build.py}`, `README.md`,
  `docs/{guide-installation.md,guide-macos-app.md,guide-working-with-agents.md}`

### API Changes

- Additive `info`-state `skill` check row in `metab doctor --json` when no managed skill
  is installed (preserves existing `checks[]` schema and
  `apps/macos/metab-contract.toml`).
- No new routes; production web UI consumes the existing
  `POST /api/plugin/github/status` route.

## Implementation Plan

### Phase 1: CLI, Backend, Doctor, and Web UI Fixes (PR A)

- [ ] Emit calm `info` `skill` check row in `doctor.py`, add macOS `brew install gh`
  remedy and local-only note in `gh_status.py`, classify `unknown flag` as `gh_too_old`
  in `gh.py`, and add `metab doctor` hints in `provider.py`.
- [ ] Fix `gh_too_old` in `activity-model.js`, `issue-page.js`, and
  `pull-commits-view.js`; fix `issues-panel.js` Retry, `outcome`, and health provider
  registration.
- [ ] Keep local-checkout Cloud Status calm when optional `gh` is unconfigured, and
  enrich web UI GitHub setup notices via `POST /api/plugin/github/status` with
  local-files-work reassurance and `metab doctor` guidance.
- [ ] Add end-to-end Python, golden, and DOM tests across all `gh` states (`gh_missing`,
  `gh_too_old`, `not_logged_in`, refused env token, `missing_scope`) and graceful local
  checkout browsing.

### Phase 2: Native macOS App 3-Part `CLI Setup` and Doctor Routing (PR B)

- [ ] Redesign `Settings -> CLI Setup` (`CLISetupPane.swift`, `SetupGuideView.swift`,
  `SetupGuide.swift`) into the three-part layout (`metab`, `gh`, Agent & Skill) sharing
  `CheckSetupModel`, with `uv`-aware missing-`metab` guidance and updated agent
  instructions.
- [ ] Fix `GitHubFailure.swift` (`gh_too_old` + private-clone upgrade hint), wire
  `openCheckSetup` and `CLI Setup…` buttons across `SettingsWindow`, `CLISetupPane`,
  `StatusView`, and `Welcome`, fix `Run Doctor Again` stale-PATH re-resolution in
  `AppDelegate`, and update `ProjectLinks.setupHelp`.
- [ ] Add Swift unit, AppKit window, `test_macos_app_pins.py`, and
  `check-setup-flows.sh` coverage for all `metab`, `gh`, and Agent Skill states.

### Phase 3: Website and Documentation Alignment (PR C)

- [ ] Update `website/template.html`, `website/index.md`, `website/build.py`,
  `README.md`, `docs/guide-installation.md`, `docs/guide-macos-app.md`, and
  `docs/guide-working-with-agents.md` around the unified three-part setup model,
  graceful local browsing without `gh`, and `metab doctor` / **Check Setup**
  diagnostics.
- [ ] Reconcile `README.md` install command with `docs/guide-installation.md` and
  `SetupGuide.swift`, and verify website build and doc discipline tests.

## Testing Strategy

- **CLI and Doctor:** `pytest` + `tryscript` goldens (`test_doctor.py`,
  `test_github_status.py`, `test_github_provider.py`, `test_github_serve.py`,
  `test_github_checkout.py`, `test_health_and_activity_meter.py`,
  `cli-doctor.tryscript.md`, `cli-github-status.tryscript.md`) exercising `gh_missing`,
  `gh_too_old` (signed-out and signed-in), `not_logged_in`, refused `GH_TOKEN`,
  `missing_scope`, `skill` uninstalled/installed/outdated, and local checkout browsing.
- **Web UI:** Browserless DOM sessions (`github-setup-guidance-behavior.js` covering
  `issues-panel.js`, `activity-session.js`, `github-issue-unanswered-session.js`,
  `github-pull-commits-session.js`) plus real Chrome connectivity checks.
- **Native macOS App:** `make -C apps/macos test` covering `CLISetupPane` 3-part
  rendering across all `metab`/`gh`/skill states, `DoctorReportTests`,
  `GitHubFailureTests` with real `GithubSignInRequiredError` strings, `StatusView`
  recovery actions, `Run Doctor Again` tool re-resolution, and
  `tests/test_macos_app_pins.py`.
- **Website and Docs:** `tests/test_website.py`, `tests/test_user_guide_values.py`,
  `tests/test_docs_discipline.py`, and `flowmark-rs==0.3.2 --auto --check`.

## Rollout Plan

Land Phases 1, 2, and 3 as three focused, locally reviewed PRs on `main` (each verified
by CI before squash-merge).
Phase 2 handles both the pre-Phase-1 (absent `skill` row) and post-Phase-1 (`info`
`skill` row) `metab doctor --json` payloads gracefully so all three PRs can develop in
parallel with zero contract coupling.

## References

- [docs/guide-installation.md](../../../guide-installation.md)
- [docs/guide-macos-app.md](../../../guide-macos-app.md)
- [plan-2026-12-30-macos-first-run-and-settings-redesign.md](plan-2026-12-30-macos-first-run-and-settings-redesign.md)
- [plan-2027-01-01-install-upgrade-uninstall-workflows.md](plan-2027-01-01-install-upgrade-uninstall-workflows.md)
- Related beads: `mb-1rl3`, `mb-dc51`, `mb-bxli`

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
