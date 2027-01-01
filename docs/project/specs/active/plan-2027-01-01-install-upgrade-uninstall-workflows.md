# Feature: Install, Upgrade, Uninstall, Skill Setup, and Website Polish

**Date:** 2027-01-01

**Author:** Maintainer and agents

**Status:** Draft

## Overview

Systematically align the entire user and agent lifecycle across the native macOS app
(`apps/macos/`), the `metab` CLI (`src/metabrowser/cli/`), the website
([metabrowser.dev](https://metabrowser.dev)), and the GitHub repository (`README.md` and
`docs/`):

1. Move the Agent Skill to a **self-installing CLI (`metab skill`)** per
   `tbd guidelines cli-agent-skill-patterns`, replacing `npx skills` as the primary
   recommendation to eliminate npm supply-chain risk and version drift.
2. Add a lightweight **`metab updates`** check (backed by PyPI and
   `https://metabrowser.dev/releases.json`), show immediately in **Settings** whether
   `metab` is behind what the current native app recommends or behind latest, add
   **Metabrowser > Check for Updates…** (styled like Check Setup, prioritizing native
   app updates above CLI updates), unify the startup **Welcome** dialog with prioritized
   update paragraphs, and clean up all install, upgrade, restart, version-mismatch, and
   uninstall copy across the macOS app and CLI in alignment with
   [Reader Messages](../../../design-system-messages.md).
3. Polish [metabrowser.dev](https://metabrowser.dev) with a **single-source content
   architecture**: eliminate arbitrary card resizing when clicking **Download for Mac**,
   source the homepage’s orientation intro and **What It’s Built For** section directly
   from `README.md` (deleting the duplicated `features:` copy in `website/index.md` so
   GitHub and `metabrowser.dev` share one authoritative source), align those bullets
   with the showcase videos, move **Full walkthrough** below the per-tab **Screenshot**
   controls, and add Lucide icons to all showcase and modal buttons.
4. Reorganize upgrade, rollback, and uninstall docs in executable order, perform a
   rigorous editorial and structural review of
   [Metabrowser System Design and Principles](../../../metabrowser-system-design.md)
   (elevating it across the main docs, `README.md`, and `metabrowser.dev`), and select a
   lightweight, cookieless, free web analytics option for `metabrowser.dev`.

## Goals

- **Safe, self-installing Agent Skill (`metab skill`):** Bundle `skills/metabrowser/` in
  the `metabrowser` wheel so users install and update the skill directly from `metab`
  (project or global scope) with atomic replacement, zero third-party `npx` risk, and
  automatic alignment with the installed CLI version.
- **Crystal-clear skill and bidirectional discovery messaging:** Make explicit what the
  skill does (lets your coding agent show you files, diffs, logs, and pull requests in
  Metabrowser) and that `Metabrowser.app` and `metab` discover each other automatically
  regardless of install order.
- **Instant update visibility in Settings, `metab updates`, Check for Updates…, and
  Welcome:** Let users immediately see in Settings whether their `metab` CLI is behind
  what the current native app recommends or behind the latest release, provide a fast
  `metab updates [--json]` CLI subcommand and **Metabrowser > Check for Updates…** menu
  item (with native-app updates prioritized above CLI updates), and run a clean
  non-blocking startup check that informs a unified **Welcome** dialog on first launch
  of each version (or when action is needed).
- **Plain, calm lifecycle copy everywhere:** Replace confusing or internal-mechanics
  prose (such as
  `"The update replaced the files they load code from, so they can fail on a page they have not shown yet."`,
  `"built before --color"`, `"in a shape this app cannot read"`, and legacy `--present`
  / `Info.plist` / `LaunchServices` jargon) with direct reader statements and fix Check
  Setup’s broken `#installation` link and swallowed App-Too-Old remedy.
- **Zero layout shift and single-source content on `metabrowser.dev`:** Keep both start
  cards strictly fixed-height on click (use a styled `<dialog>` for post-download
  instructions), render the homepage’s orientation intro and **What It’s Built For**
  section directly from `README.md` (eliminating duplicate feature rewrites in
  `website/index.md`), place **Full walkthrough** below the per-tab action row, and add
  Lucide v1.17.0 icons to Play/Pause, Screenshot, Full walkthrough, Download, and Close.
- **Strong, prominent System Design and Principles:** Restructure
  [docs/metabrowser-system-design.md](../../../metabrowser-system-design.md) with clear
  `Motivation and Rationale`, `System Design`, and `Design Principles` sections, remove
  implementation bloat and em dashes, and feature it prominently on `metabrowser.dev`,
  in `README.md`, and in `docs/README.md`.
- **Simple, lightweight, cookieless web analytics:** Choose and wire a free, minimal
  analytics option that needs no cookie banner and works on Render Static Sites without
  changing Namecheap DNS.

## Non-Goals

- Building an in-app macOS auto-updater (Sparkle) or Homebrew Cask tap.
- Changing the semantic versioning contract between `metab` and `Metabrowser.app`
  ([Choosing a Version](../../../dev-publishing.md#choosing-a-version)) or changing
  machine-readable JSON field names and exit codes in `metab doctor --json` or
  `metab open --json`.
- Adding cookie-based trackers, third-party ad pixels, or heavy analytics SDKs.

## Background

Audit findings across `apps/macos/`, `src/metabrowser/cli/`, `website/`, `README.md`,
and `docs/`:

1. **Supply-chain exposure and drift in `npx skills`:** Recommending `npx skills add` as
   the primary Agent Skill installer pulls in Node/npm and a moving third-party
   installer package (a growing supply-chain target) while floating against `main`
   instead of matching the user’s installed `metab` release.
   Per `tbd guidelines cli-agent-skill-patterns`, a CLI-backed tool whose skill must
   stay matched across upgrades belongs at **Rung L2 (Self-Installing CLI)**.
2. **Confusing restart sheet and singular/plural bug (`RuntimeUpgrade.swift:34-41`):**
   Updating `metab` while folders are open explains Python lazy module loading
   (`"The update replaced the files they load code from, so they can fail on a page they have not shown yet."`),
   embeds dev commit hashes (`0.21.0.dev14+bca77e9`), and uses plural `"they"` /
   `"them"` / `"Restart Servers"` even for 1 folder.
3. **Broken link and swallowed App-Too-Old remedy (`DoctorReport.swift:386-391`,
   `ProjectLinks.swift:15`):** Any non-`ok` `metab` check in **Help > Check Setup…**
   discards `doctor.py`’s structured remedy (including the GitHub Releases link when the
   macOS app is too old) and replaces it with `"See the README for runtime setup."`
   pointing to `#installation`, which does not exist in `README.md`.
4. **First-run boilerplate on returning users and warning styling on success:**
   `StartupSetupPrompt` opens with `"Welcome!"` and
   `"Either you are setting up Metabrowser for the first time..."` even for
   outdated/broken installs; `Choose metab…` displays an orange warning triangle on a
   normal trusted selection; and `LaunchLocation.swift` implies an in-app updater exists
   (`"A copy here cannot be updated"`).
5. **Website layout shift, showcase hierarchy, and missing icons:** Clicking **Download
   for Mac** reveals `.mac-guide` inside `.mb-start-mac`, expanding the card and
   breaking the equal-height 50/50 card pair; **Full walkthrough** sits beside the
   per-tab **Screenshot** control instead of below it; Play/Pause and modal Close lack
   Lucide icons; and the homepage omits `README.md`’s strong two-paragraph orientation
   (Recent, Treemap, Activity, Code, and CLI-to-window handoff).
6. **Uninstall ordering bug (`docs/guide-installation.md:547-562`):** Tells users to
   click **Help > Open Logs Folder** after quitting and trashing `Metabrowser.app` and
   omits concrete cleanup paths and skill removal.

## Design

### 1. Self-Installing Agent Skill (Rung L2: `metab skill`)

Follow `tbd guidelines cli-agent-skill-patterns`,
`tbd docs show agent-skill-bundle-publication`, and
`tbd docs show agent-skill-distribution`:

- **Single source of truth:** Keep `skills/metabrowser/` (`SKILL.md` and
  `agents/openai.yaml`) in the repository and include it in the Python wheel via
  `pyproject.toml` `[tool.hatch.build.targets.wheel.force-include]` (the same mechanism
  used for `metab docs` manuals), with a drift test guaranteeing the wheel copy matches
  `skills/metabrowser/` byte for byte.
- **CLI surface (`metab skill`):**
  - `metab skill install [--global | --project] [--dir <path>]` (defaulting to
    `--global` at `~/.agents/skills/metabrowser` or `--project` at
    `.agents/skills/metabrowser`; explicit flag required in non-interactive shells or
    clear default documented):
    - Uses **atomic sibling-directory replacement** (stage complete bundle in sibling
      temp dir -> validate `SKILL.md` frontmatter, relative links, and
      `agents/openai.yaml` -> swap existing directory to rollback path -> rename staged
      directory into place -> remove rollback; restore on failure).
    - Idempotent: re-running `metab skill install` after
      `uv tool install metabrowser@latest` cleanly updates the installed skill to match
      the new CLI version.
    - Optional `--claude` (or `--link-claude`) convenience if a user’s agent harness
      reads `~/.claude/skills/metabrowser` or `.claude/skills/metabrowser` in addition
      to `.agents/skills/metabrowser`.
  - `metab skill status [--json]`: reports installed project and global skill paths and
    whether each matches the current `metab` release’s bundled skill digest.
  - `metab skill uninstall [--global | --project] [--dir <path>]`: removes only the
    managed `metabrowser` skill directory cleanly.
  - `metab skill show`: prints the bundled `SKILL.md` to stdout for quick inspection.
- **Upgrade detection in `metab doctor`:** Add an informational/advisory check in
  `metab doctor` when an installed `metabrowser` skill copy exists in `~/.agents/skills`
  or `.agents/skills` whose content differs from the installed `metab` wheel, suggesting
  `metab skill install --global` (or `--project`).
- **Clear documentation across `README.md`, `metabrowser.dev`, and guides:**
  - Lead with **what the skill does**: teaches your coding agent how to open files,
    diffs, agent logs, and pull requests directly in your Metabrowser window, inspect
    the same data from the CLI, and author Guided Reviews.
  - Lead with `metab skill install --global` (available across all repos) or
    `metab skill install --project` (committed or local to one repository), noting that
    both scopes work and re-running after a CLI update keeps the skill in sync.
  - State **bidirectional CLI <-> macOS app discovery** clearly in one place on both
    `README.md`, `metabrowser.dev`, and `docs/guide-installation.md`: installing
    `Metabrowser.app` discovers `metab`, and installing `metab` discovers
    `Metabrowser.app` (`metab open` hands targets to the native app when installed, or
    opens a web browser otherwise; install in either order).
  - Demote manual folder copy (and a pinned `npx skills@<version>` automation note) to a
    brief secondary fallback note rather than the primary install command.

### 2. Version Checking (`metab updates`), Settings Status, and Unified Welcome Flow

Keep all update intelligence in one testable Python command (preserving CLI/UI parity)
and surface it consistently across Terminal, **Metabrowser > Check for Updates…**,
**Settings**, and startup **Welcome**:

#### A. Static Release Manifest (`https://metabrowser.dev/releases.json`) + `metab updates`

- **`website/build.py` emits `releases.json`** alongside `index.html`
  (`Cache-Control: no-cache` on Render’s global CDN, zero GitHub API rate limits, zero
  auth):
  ```json
  {
    "schema_version": 1,
    "macos": {
      "latest": "0.3.2",
      "minimum_cli": "0.21.0",
      "download_url": "https://github.com/jlevy/metabrowser/releases/download/macos-v0.3.2/Metabrowser-0.3.2-arm64.dmg",
      "release_url": "https://github.com/jlevy/metabrowser/releases/tag/macos-v0.3.2"
    },
    "website_url": "https://metabrowser.dev",
    "docs_url": "https://metabrowser.dev/docs/"
  }
  ```
  `macos.latest` is read directly from `apps/macos/PUBLISHED_VERSION` and
  `macos.minimum_cli` from `MetabRequirement.minimumRelease` in `MetabVersion.swift`
  (pinned by unit tests).
- **`metab updates [--json] [--refresh] [--app-version V] [--app-min-cli V]`:**
  - Compares installed `metab` against: (1) the native app’s required/recommended
    minimum CLI (`MetabrowserMinimumMetab` from the installed app bundle or
    `--app-min-cli`, evaluated **locally and offline**), and (2) the latest published
    PyPI release (`https://pypi.org/pypi/metabrowser/json`, authoritative with no low
    unauthenticated rate limit).
  - Compares the installed macOS app (`CFBundleShortVersionString` or `--app-version`)
    against `macos.latest` from `https://metabrowser.dev/releases.json`.
  - Respects `METABROWSER_OFFLINE=1`, uses a short bounded timeout (e.g. 4 s), caches
    remote answers briefly in `~/.cache/metabrowser/update-check.json` (bypassed by
    `--refresh`), and never fails local comparisons if offline.
  - Emits prioritized recommendations in both human-readable text and `--json`:
    1. **Native macOS app update (Priority 1 / Highest):** When
       `installed_app < latest_macos` (or CLI requires a newer app).
       Recommends updating the native app first: visit `https://metabrowser.dev`,
       download the latest disk image, quit Metabrowser, replace it in Applications, and
       reopen.
    2. **CLI behind app’s recommended minimum (Priority 2):** When
       `installed_cli < app_minimum_cli`. Recommends updating `metab` immediately
       (`uv tool install metabrowser@latest` or opening Settings > CLI Setup).
    3. **Newer CLI published on PyPI (Priority 3):** When
       `installed_cli >= app_minimum_cli` and `installed_cli < latest_cli`. Offers calm
       optional update guidance (`uv tool install metabrowser@latest` / Settings > CLI
       Setup).
    4. **Up to date:** Confirms both `Metabrowser.app` and `metab` are current.

#### B. Native macOS App: Menu, Updates Tab, Settings Visibility, and Welcome Flow

- **Menu item (`MainMenu.swift`):** Add **Check for Updates…** right below **Settings…**
  (`⌘,`) in the **Metabrowser** app menu.
  Selecting it opens **Settings** directly to the **Updates** tab and runs a fresh check
  (`metab updates --json --refresh`).
- **Updates tab (matching `CheckSetupPane` visual language):**
  - Shows clear status rows for **Metabrowser.app** (installed vs.
    latest) and **`metab` CLI** (installed vs.
    app-recommended minimum vs.
    latest), plus a **Check Again** button and last-checked timestamp.
  - **Prioritized action cards:**
    - If **native app** is out of date (highest priority): prominent card with a direct
      **Open metabrowser.dev** button and plain 3-step instructions (quit Metabrowser,
      download the latest disk image and drag it to Applications to replace your current
      copy, then reopen).
    - If **`metab` CLI** is behind the app’s recommended minimum or behind latest: clear
      card with an **Open CLI Setup** button (jumping straight to **Settings > CLI
      Setup** with the copyable update command).
    - If both are current: calm confirmation row
      (`Metabrowser and metab are up to date.`).
- **Instant status in Settings > CLI Setup:**
  - Always displays the installed `metab` version alongside the version this app
    recommends/requires (`e.g., metab 0.21.0 · app recommends 0.21.0+`), immediately
    flagging offline if `metab` is behind what the current app recommends, and surfacing
    the latest cached `metab updates` banner whenever either the native app or CLI is
    out of date.
- **Unified Startup Welcome and Update Check (`StartupSetupPrompt.swift` /
  `CLISetupPromptWindow.swift`):**
  - Runs a non-blocking background `metab updates --json` check at launch (honoring
    cache TTL and `METABROWSER_OFFLINE=1`).
  - Tracks `lastWelcomedAppVersion` per bundle ID in `UserDefaults`:
    - **First launch of a new app version (everything current):** Shows a concise,
      friendly **Welcome to Metabrowser `<version>`** window stating that everything is
      up to date and linking to documentation at
      [metabrowser.dev/docs](https://metabrowser.dev/docs/) and
      [metabrowser.dev](https://metabrowser.dev).
    - **First launch OR returning launch when setup/update action is needed:** Shows the
      same clean Welcome header followed by prioritized paragraphs:
      1. Native app update paragraph (highest priority) with **Download on
         metabrowser.dev** link and replace-and-reopen guidance.
      2. CLI setup/update paragraph (missing, behind app minimum, or behind latest) with
         **Open CLI Setup** button.
    - **Subsequent normal launches when everything is current:** Opens folders quietly
      with no modal interruption.

### 3. Shared Vocabulary and Copy Rules (macOS App and CLI)

Every surface follows [Reader Messages](../../../design-system-messages.md) plus four
lifecycle conventions:

| Concept | Standard wording | Avoid |
| --- | --- | --- |
| The CLI executable | `metab` or `the metab CLI` | `server runtime`, `the runtime`, `new tools` (when referring to `metab`) |
| Routine version bump | `Update` (`Update metab`, `Update Metabrowser`) | Mixing `Upgrade` and `update` in the same prompt |
| Standard CLI install/update command | `uv tool install metabrowser@latest` (and `pipx upgrade metabrowser`) | `uv tool install --upgrade 'metabrowser>=...'` or `pipx install --force` |
| Version display in reader alerts | Release number (`0.21.0`) or `"an earlier version"` in body prose; full dev version only in Settings, Check Setup, and About | Raw commit hashes or `devN+sha` embedded in alert sentences |

#### Proposed Copy Adjustments (Before and After)

| Surface and Location | Current Copy | Proposed Copy |
| --- | --- | --- |
| **CLI updated restart sheet** (`RuntimeUpgrade.swift:34-41`, `AppDelegate.swift:1497-1498`) | Title: `metab was updated to <new>`<br>Body: `<N> open folders run servers started from metab <old>. The update replaced the files they load code from, so they can fail on a page they have not shown yet. Restart them to run <new>? Each window reloads its page.`<br>Buttons: `Restart Servers` / `Not Now` | Title (1): `Restart open folder for metab <new>?`<br>Title (N): `Restart open folders for metab <new>?`<br>Body (1): `1 open folder is still running an earlier version of metab. Restarting reloads its page with <new>.`<br>Body (N): `<N> open folders are still running an earlier version of metab. Restarting reloads their pages with <new>.`<br>Buttons: `Restart Folder` / `Restart Folders` and `Later` |
| **Startup prompt: missing** (`StartupSetupPrompt.swift:68-78`) | `Welcome!` + `Either you are setting up Metabrowser for the first time, or you need to reconfigure your CLI. Metabrowser requires the metab CLI to run...` | Headline: `Set up the metab CLI`<br>Body: `Metabrowser needs the metab CLI to browse folders and GitHub repositories. Open CLI Setup to install it.`<br>Buttons: `Open CLI Setup` / `Not Now` |
| **Startup prompt: outdated** (`StartupSetupPrompt.swift:82-90`) | `Welcome!` + `Either you are setting up... found metab <ver> (built before --color).` | Headline: `Update metab to <min> or later`<br>Body: `Metabrowser found metab <ver>, which is older than the <min> required by this app. Open CLI Setup for the update command.` *(for same-minor old dev builds: `Metabrowser found an earlier development build of metab <ver> that is not compatible with this app.`)* |
| **Startup prompt: unusable / untrusted** (`StartupSetupPrompt.swift:93-101`) | `Welcome!` + `Either you are setting up... could not validate / automatic discovery skipped...` | Unusable: `Could not verify metab` / `Metabrowser could not run the installed metab CLI. Open CLI Setup to inspect or update it, or check GitHub Releases if this app needs an update.`<br>Untrusted: `Confirm your metab location` / `Automatic discovery skipped the installed metab because its folder is writable by other users or groups (common with Homebrew). Open CLI Setup and use Choose metab… if you trust it.` |
| **Settings > CLI Setup lead and idle** (`SetupGuideView.swift:17`, `CLISetupPane.swift:8-9, 187-193`) | Always `Follow these one-time steps to set it up.`; `Refresh checks for new tools...`; `No metab is selected. Refresh looks for one, and Choose metab… picks one.` | Situation-specific lead (install vs. update vs. pick); `Click Refresh after updating metab, Git, gh, or fdu. Use File > Restart Server for folders that are already open.`; `No metab CLI selected. Click Refresh to search automatically, or Choose metab… to pick a file.` |
| **Successful `Choose metab…` notice** (`AppDelegate.swift:1178-1184`, `CLISetupPane.swift:58-65`) | Orange warning triangle + `Folders already open keep their server until you restart it with File > Restart Server or Retry.` | Neutral info icon (warning only if untrusted) + `Selected metab <ver>. Already-open folders keep their previous version until restarted.` + inline **Restart Open Folders** button when open folders differ |
| **Flag shortfall / probe failure** (`MetabVersion.swift:88`, `RuntimeDiscovery.swift:222`) | `built before --color`; `--color never --version printed: ...` | `incompatible development build`; `did not respond to version check` |
| **Disk image / Downloads notice** (`LaunchLocation.swift:69-79`) | `...which is read-only, as a disk image is... A copy here cannot be updated...` / `...drag it from there... A copy run this way cannot be updated.` | Disk image: `Metabrowser is running from the “<vol>” disk image. Drag Metabrowser to Applications, quit this copy, and open it from Applications so it keeps working after the disk image is ejected and can receive targets from metab open.`<br>Downloads: `Metabrowser was opened from a temporary location. Quit Metabrowser, move it to Applications in Finder, and open it from there so it can receive targets from metab open.` |
| **Check Setup `metab` remedy** (`DoctorReport.swift:386-391`, `ProjectLinks.swift:15`) | `See the README for runtime setup.` -> `github.com/jlevy/metabrowser#installation` (broken anchor; swallows App-Too-Old remedy) | Preserve `doctor.py`’s structured remedy (including GitHub Releases link when app is too old); route CLI setup links to `https://metabrowser.dev/docs/installation.html` |
| **Unreadable JSON / waiting / cache alert** (`DoctorReport.swift:361`, `StatusView.swift:69`, `OpenURLPanel.swift:318`, `PresentPlan.swift:191-195`) | `in a shape this app cannot read`; `once it has a metab it can run`; `Waiting for the server runtime…`; `Upgrade metab ... Click Open CLI Setup… to update metab.` | `This version of Metabrowser could not read the output from metab. Update Metabrowser from GitHub Releases.`; `Metabrowser needs the metab CLI before it can open <folder>.`; `Waiting for the metab CLI…`; `Update metab to open <name>` / `Your cache was written by a newer version of metab. Update metab in CLI Setup, then try again.` |
| **CLI `metab open` and `metab doctor`** (`present.py:808-920`, `doctor.py:127-132, 397-425`) | Names `--present`, `Info.plist`, `CFBundleShortVersionString`, `MetabrowserOpensURLs`, `LaunchServices`, `uv tool install --upgrade 'metabrowser>=...'`, `pipx install --force`, no `c-first` command | Replace `--present` with `metab open`; plain actionable app-missing/app-too-old messages; `uv tool install metabrowser@latest`, `pipx upgrade metabrowser`, copyable `uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'` |

### 4. Website Layout Stability, Orientation Prose, Showcase Hierarchy, and Lucide Icons

- **Zero card resizing on Download click (`website/template.html`, `website/site.js`,
  `website/site.css`):**
  - Remove the in-card expanding `.mac-guide` block from `.mb-start-mac`. Both start
    cards stay identical height and never reflow when interacted with (`CLS = 0`).
  - Keep `v$version` in the macOS card meta line
    (`macOS 26+ · Apple silicon · v$version`) and a clean note linking to the
    Installation Guide and GitHub Release notes/checksums.
  - Clicking **Download for Mac** triggers the DMG download and opens a compact, styled
    native `<dialog id="mac-install-dialog">` (matching the walkthrough modal’s surface,
    shadow, and Lucide `x` Close button) showing two brief sections:
    - **First time:** Drag **Metabrowser.app** to **Applications**, open it, and follow
      the setup prompt to install `uv` and `metab` (both the app and CLI discover each
      other automatically).
    - **Updating an existing copy:** Quit Metabrowser (`⌘Q`) first, drag the new app to
      **Applications** and choose **Replace**, then reopen.
- **Single-source content architecture (zero hand-duplicated feature rewrites)
  (`README.md`, `website/index.md`, `website/manuals.py`, `website/build.py`):**
  - Audit and eliminate content duplication between `README.md`, `website/index.md`, and
    `docs/`: keep only website-specific framing in `website/index.md` (hero headline,
    **Why a New Browser?**, 1-line video captions tied to `website/clips.yml`, curated
    manual highlight cards, and Colophon), and source shared product orientation and
    feature descriptions directly from `README.md`:

| Content block | Single authoritative source | Rendered surfaces |
| --- | --- | --- |
| Orientation intro (2 concise paragraphs) | `README.md` opening paragraphs (before `## Quick Start`), refined so paragraph 2 cleanly orients readers to Recent, Treemap, Activity, Code, and CLI-to-window handoff | GitHub `README.md` + `metabrowser.dev` orientation intro |
| **Why a New Browser?** | `website/index.md` (author note) | `metabrowser.dev` |
| **Selected Features** (7 clips) | `website/index.md` + `website/clips.yml` | `metabrowser.dev` |
| **What It’s Built For** (6 cards / bullets) | `README.md` `## What It’s Built For`, parsed directly by `website/manuals.py` (`readme_feature_cards()`) and rewritten via `manuals.rewrite()` so inline `docs/*.md` links resolve to `/docs/*.html` inside `<div class="mb-card">` (zero nested `<a>` tags, zero duplicated `features:` YAML in `website/index.md`) | GitHub `README.md` + `metabrowser.dev` homepage + `/docs/quick-start.html` |
| All 21 manuals | `README.md` + `docs/README.md` + `docs/*.md` | GitHub + `metab docs` + macOS app + `metabrowser.dev/docs/` |

- Refine the 6 bullets of `README.md`’s `## What It’s Built For` (and its second opening
  paragraph) so they read crisply both as GitHub bullets and as balanced 2x3 homepage
  cards aligned with the 7 showcase videos (`Overview`, `Treemap`, `Pull requests`,
  `Commits`, `Documents`, `Quick Search`, `Grouping`).

- Minor intentional overlap remains acceptable only in `README.md`’s `## Quick Start`
  prose (formatted for GitHub readers) vs.
  `website/template.html`’s interactive 2-card **Try Metabrowser** strip, with their
  shared `uvx` command and macOS floor verified automatically by
  `website/manuals.py::quick_start()`.

- **Showcase control hierarchy and Lucide v1.17.0 icons (`website/visuals.py`,
  `website/template.html`, `website/site.js`, `website/site.css`):**
  - Keep the `.mb-showcase-foot` row strictly contextual to the active tab: tab caption
    on the left, **Pause / Play** button + **Screenshot** link on the right.
  - Move **Full walkthrough** (`#tour`) out of `.mb-showcase-foot` into its own calm,
    centered action row *below* the showcase frame/caption so per-tab actions and the
    full-product tour are visually distinct.
  - Add Lucide v1.17.0 (ISC, already credited in `credits.txt`) SVGs to
    `website/visuals.py` and render them cleanly inside every interactive button/action:
    - **Play / Pause** (`#play`): Lucide `play` and `pause` (toggling cleanly with
      `aria-label` / text label)
    - **Screenshot** (`#screenshot`): Lucide `image` (already present)
    - **Full walkthrough** (`#tour`): Lucide `film` (or `circle-play`)
    - **Dialog Close** (walkthrough modal and Mac install dialog): Lucide `x`
    - **Download for Mac** (`#download`): Lucide `download`

### 5. Docs Alignment, System Design and Principles Review, and Web Analytics

#### Upgrade and Uninstall Docs (`docs/guide-installation.md`, `docs/guide-macos-app.md`)

- Add `### Update the macOS App` covering both `metabrowser.dev` and GitHub Releases,
  explicitly stating **Quit Metabrowser (`⌘Q`) first** before replacing in Applications
  and noting that signed upgrades preserve settings, session, and folder permissions.
- Simplify `### Upgrade and Roll Back` (drop stale `0.19.0` / `0.2.0 alpha` prose).
- Reorder `## Uninstall` so every step actually works in sequence:
  1. Optional **Metabrowser > Clear Website Data…** while the app is open.
  2. Quit Metabrowser (`⌘Q`) and move `/Applications/Metabrowser.app` to Trash; optional
     cleanup of `~/Library/Logs/Metabrowser`,
     `~/Library/Application Support/Metabrowser`, and
     `defaults delete io.github.jlevy.metabrowser`.
  3. Stop `metab serve`, optional `metab cache clean --all --apply`, then
     `uv tool uninstall metabrowser` (or `pipx uninstall metabrowser`) and optional
     removal of `~/.cache/metabrowser`, `~/.config/metabrowser`,
     `~/.local/state/metabrowser`.
  4. `metab skill uninstall --global` / `--project` (or remove
     `.agents/skills/metabrowser`).

#### Rigorous Review and Prominence of `docs/metabrowser-system-design.md`

Review and restructure
[Metabrowser System Design and Principles](../../../metabrowser-system-design.md) so it
reads as a coherent, timeless architectural manifesto rather than a flat list of 16
headings with uneven implementation detail:

- **Clear top-level hierarchy:** Group the document into three clean `##` sections with
  nested `###` subsections so the docked outline and `metab docs design` are easy to
  scan:
  1. **`## Motivation and Rationale`** (the agent-scale browsing problem, **Why a New
     Browser?**, and **Where Metabrowser Fits** covering Finder, VS Code, Claude Code /
     Codex / Antigravity desktop apps, and GitHub).
  2. **`## System Design`** (source-first inventory vs.
     file views, pinned Git lifetimes vs.
     live GitHub metadata, single address/kind/model surface shared by web shell, macOS
     app, CLI, and plugins, plus the local-only security boundary).
  3. **`## Design Principles`** (`###` subsections for local performance at scale, live
     files and self-explaining folders including Code Analysis, documents as documents,
     extensible views, Git/GitHub and Guided Reviews, fast online and graceful offline,
     large diffs, reading/reviewing focus, full CLI parity for agents, typography for
     hours of reading, and discoverable keyboard controls).
- **Editorial tightening:** Remove the 2 em dashes (lines 152-153), trim pasted
  implementation details from **Stay Fast Online and Graceful Offline** (DOM IDs
  `#nav-network-btn` / `#network-status-panel`, exact header button ordering, and
  internal `project/specs/` links belong in architecture/design-system docs rather than
  a principles manifesto), standardize `The macOS App`, and ensure every principle is
  crisp and proportional in depth.
- **Make it prominent across GitHub and `metabrowser.dev`:**
  - Link to `docs/metabrowser-system-design.md` directly from the end of **Why a New
    Browser?** on `metabrowser.dev` (`website/index.md`) and include **System Design and
    Principles** in `manuals_highlights` on the homepage.
  - List **System Design and Principles** explicitly in `README.md`’s `## Documentation`
    section and label it **System Design and Principles** in `website/manuals.py`
    `NAV_GROUPS` and `docs/README.md`.

#### Lightweight, Privacy-Friendly Web Analytics Comparison for `metabrowser.dev`

All four candidates below are **cookieless** (no GDPR consent banner required), add **1
to 3.5 KB** of deferred JS, and work on Render Static Sites with Namecheap BasicDNS
(zero DNS migration required):

| Option | Free Tier | Script Size | Setup Effort | Strengths | Trade-Offs |
| --- | --- | --- | --- | --- | --- |
| **1. Cloudflare Web Analytics** *(Recommended for simplest free setup)* | **100% free**, unlimited traffic | ~2 KB beacon | 2 min: add `metabrowser.dev` in Cloudflare Web Analytics (no DNS change needed), paste 1 `<script defer>` tag | Forever free; built-in Core Web Vitals (LCP, CLS, INP); zero infra; zero cookies | No custom event tracking (e.g. DMG click counts); granular raw view is 7 days; CWV Chromium-only |
| **2. GoatCounter** *(Recommended if open-source / minimalist matters most)* | **Free** for personal / open-source (donations optional) | ~3.5 KB | 2 min: create `metabrowser.goatcounter.com`, paste 1 `<script async>` tag | Open-source; ultra-clean single-page dashboard; supports basic custom events (can count Download clicks!); optional `<noscript>` pixel | Commercial use requires paid plan (~€5/mo); minimalist UI |
| **3. Umami Cloud (Hobby)** *(Recommended if you want rich click events + modern UI)* | **Free** up to 100k events/mo (1 site, 6 mo retention) | ~2 KB | 3 min: create site on Umami Cloud, paste 1 `<script defer>` tag + optional `data-umami-event` attributes | Open-source (MIT); modern UI; built-in custom events (`data-umami-event="download-mac"` on the CTA!) without custom JS | 100k events/mo cap and 6-month retention on free tier (Pro is $20/mo, or self-host free) |
| **4. Plausible Cloud** | Paid (~$9/mo; no free cloud tier) | ~1 KB | 3 min | Gold-standard single-page dashboard, UTM/goal tracking, email digests | Recurring subscription for cloud (or self-host CE) |

**Integration hygiene:** Once an option is chosen, inject the public beacon `<script>`
strictly via a build-time template slot in `website/build.py` (disabled in offline/local
builds unless enabled, or gated on a single public site token that passes
`devtools/public_hygiene.py`, with zero cookies and `defer`/`async` so first paint and
CLS stay untouched).

## Implementation Plan

### Phase 1: Self-Installing Agent Skill (`metab skill`) and Bidirectional Discovery Docs

- [ ] Include `skills/metabrowser/` in the Python wheel (`pyproject.toml`) with a drift
  test ensuring the packaged copy matches `skills/metabrowser/` byte for byte.
- [ ] Implement `metab skill` (`install`, `status`, `uninstall`, `show`) with atomic
  sibling-directory replacement (`agent-skill-bundle-publication`), `--global`
  (`~/.agents/skills/metabrowser`) and `--project` (`.agents/skills/metabrowser`)
  scopes, and `metab doctor` staleness check for installed skill copies.
- [ ] Update `README.md`, `docs/guide-installation.md`,
  `docs/guide-working-with-agents.md`, and `skills/metabrowser/SKILL.md` to make
  `metab skill install` primary, demote `npx skills`, explain clearly what the skill
  does, and state bidirectional `Metabrowser.app` <-> `metab` discovery.
- [ ] Add parity/golden coverage and unit + failure-injection tests for `metab skill`.

### Phase 2: Update Check (`metab updates`), macOS Updates and Welcome UI, and Lifecycle Copy Fixes

- [ ] Emit static `releases.json` from `website/build.py` (driven by
  `apps/macos/PUBLISHED_VERSION` and `MetabRequirement.minimumRelease`) and implement
  `metab updates [--json] [--refresh]` (checking local app minimum offline, PyPI for
  latest CLI, and `metabrowser.dev/releases.json` for latest macOS app, with bounded
  timeout, short cache, `METABROWSER_OFFLINE=1` support, and prioritized
  native-app-first recommendations).
- [ ] Add **Metabrowser > Check for Updates…** right next to **Settings…** in
  `MainMenu.swift`, add the **Updates** Settings tab (matching `CheckSetupPane` styling,
  with **Open metabrowser.dev** for native app updates and **Open CLI Setup** for CLI
  updates), and show live CLI-vs-recommended and outdated-app/CLI status immediately in
  **Settings > CLI Setup**.
- [ ] Unify startup **Welcome** (`StartupSetupPrompt.swift` /
  `CLISetupPromptWindow.swift`): track `lastWelcomedAppVersion`, show a warm welcome +
  `metabrowser.dev/docs/` link on first run of a version when everything is current, and
  append prioritized update paragraphs (native app first, then CLI) when either is out
  of date or missing.
- [ ] Rewrite `RuntimeUpgrade.swift` and `AppDelegate.offerRestart` copy (singular and
  plural, release-only version in prose, `Restart Folder(s)` / `Later`).
- [ ] Fix `ProjectLinks.swift` (`installationGuide` URL) and `DoctorReport.swift` so
  Check Setup preserves `doctor.py`’s App-Too-Old GitHub Releases remedy.
- [ ] Tailor `SetupGuide.swift`, `SetupGuideView.swift`, and `CLISetupPane.swift` across
  `.missing`, `.outdated`, `.unavailable`, and `.untrusted`; fix warning styling on
  trusted `Choose metab…` + inline **Restart Open Folders** action; remove
  `"built before --color"` and `"--color never --version"`.
- [ ] Clean up `LaunchLocation.swift`, `StatusView.swift`, `OpenURLPanel.swift`,
  `PresentPlan.swift`, `src/metabrowser/cli/doctor.py`, and
  `src/metabrowser/cli/present.py`.
- [ ] Update Swift and Python unit/golden tests (`make macos-test`, `make verify`,
  including parity/golden coverage for `metab updates` and `releases.json`).

### Phase 3: `metabrowser.dev` Stability, Single-Source Content, Showcase Hierarchy, and Lucide Icons

- [ ] Replace the expanding `.mac-guide` inside `.mb-start-mac` with a fixed-layout card
  (`v$version` + release-notes link) and a clean `<dialog id="mac-install-dialog">`
  covering both first-time install and quit-then-replace updates (`CLS = 0`).
- [ ] Implement single-source content parsing in `website/manuals.py` and
  `website/build.py`: source the homepage orientation intro and **What It’s Built For**
  6-card grid directly from `README.md` (removing duplicated `features:` YAML from
  `website/index.md`), and polish `README.md`’s second intro paragraph and 6 **What It’s
  Built For** bullets so they align cleanly with the 7 showcase videos.
- [ ] Move **Full walkthrough** (`#tour`) onto its own centered row below
  `.mb-showcase-foot` (keeping Play/Pause and Screenshot contextual to the active tab).
- [ ] Add Lucide v1.17.0 icons (`play`, `pause`, `x`, `film`, `download`) in
  `website/visuals.py` and wire them into Play/Pause, Screenshot, Full walkthrough,
  Download for Mac, and modal Close buttons.
- [ ] Update `tests/test_website.py`, `tests/test_website_manuals.py`, and
  `explorations/gui-demo/website/check.mjs` (verifying zero card height change on click,
  single-source **What It’s Built For** rendering, and zero CLS).

### Phase 4: Docs Polish, System Design and Principles Review, and Web Analytics

- [ ] Update `docs/guide-installation.md` (`### Update the macOS App`, simplified
  `### Upgrade and Roll Back`, executable-order `## Uninstall` with concrete paths and
  `metab skill uninstall`) and `docs/guide-macos-app.md`.
- [ ] Perform a full editorial and structural review of
  `docs/metabrowser-system-design.md` (`## Motivation and Rationale`,
  `## System Design`, `## Design Principles`, remove implementation bloat and em dashes,
  add missing modern principles like Guided Reviews, Code Analysis, and local-only
  security) and feature it prominently in `website/index.md` (**Why a New Browser?** +
  `manuals_highlights`), `website/manuals.py` (`NAV_GROUPS`), `README.md`
  (`## Documentation`), and `docs/README.md`.
- [ ] Wire the selected cookieless analytics snippet (Cloudflare Web Analytics,
  GoatCounter, or Umami Cloud) cleanly in `website/build.py`, verify headers/CSP/CLS and
  `devtools/public_hygiene.py`, and confirm live events on `https://metabrowser.dev`.

## Testing Strategy

- **Skill installer tests:** Atomic directory replacement, idempotent upgrade, rollback
  on simulated failure, wheel-vs-repo drift test, `--global` vs.
  `--project` isolation, `metab skill uninstall` ownership safety, and `metab doctor`
  staleness detection.
- **Swift tests (`make macos-test`):** Singular vs.
  plural restart sheets, dev-version stripping, tailored 4-state startup prompts, Check
  Setup preserving App-Too-Old GitHub Releases remedies, and neutral styling on trusted
  `Choose metab…`.
- **Website and browser tests (`tests/test_website.py`, `check.mjs`):** Assert
  `.mb-start-mac` bounding-box height is unchanged before and after clicking **Download
  for Mac**, `<dialog id="mac-install-dialog">` opens and closes cleanly, `#tour`
  renders outside `.mb-showcase-foot`, Lucide SVGs render on every showcase/modal
  button, and zero horizontal overflow or CLS.
- **Docs and parity (`make verify`):** `tests/test_docs_discipline.py`,
  `tests/test_reader_messages.py`, `devtools/check_parity.py`,
  `devtools/public_hygiene.py`.

## Rollout Plan

1. Land Phases 1 through 4 cleanly on `main` (each phase is one focused PR, or Phases 3
   and 4 combined once the analytics choice is confirmed).
2. Render automatically deploys `metabrowser.dev` on merge of Phases 3 and 4.
3. Ship Phases 1 and 2 in the next paired CLI (`v0.22.0`) and macOS app (`macos-v0.3.3`)
   release using the
   [Routine Release Matrix](../../../dev-publishing.md#routine-release-matrix-cli-app-and-paired).

## Open Questions

1. **Web analytics choice:** Which option do you prefer for `metabrowser.dev`?
   - **Cloudflare Web Analytics** (100% free forever, Core Web Vitals, zero caps, no
     custom click events)
   - **Umami Cloud Hobby** (free up to 100k events/mo, modern UI, easy
     `Download for Mac` click tracking)
   - **GoatCounter** (open-source, free for personal/OSS, minimalist UI, supports click
     events)
2. **`metab skill install` default scope and Claude symlink:** Should bare
   `metab skill install` default to `--global` (`~/.agents/skills/metabrowser`) or
   require choosing `--global` vs.
   `--project`? And should it also create a `.claude/skills/metabrowser` symlink/copy
   when `--claude` is passed (or only manage `.agents/skills/metabrowser` by default)?
3. **`Choose metab…` restart offer:** Inline **Restart Open Folders** button in Settings
   \> CLI Setup (recommended) or the same modal restart sheet as in-place updates?

## References

- `tbd guidelines cli-agent-skill-patterns`
- `tbd docs show agent-skill-bundle-publication` and `agent-skill-distribution`
- [Reader Messages](../../../design-system-messages.md)
- [Publishing and Routine Release Matrix](../../../dev-publishing.md)
- [Installation Guide](../../../guide-installation.md)
- [The macOS App Guide](../../../guide-macos-app.md)
- [Website Render Deployment Plan](plan-2026-12-31-metabrowser-website-render-deploy.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
