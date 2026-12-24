# Feature: Status Messages, Error Surfacing, and Compatibility Rigor

**Date:** 2026-12-23

**Author:** Joshua Levy, with Antigravity

**Status:** Implemented across Phases 1–3 (PRs stacked under `mb-wsly`, awaiting final
merge and local verification under `mb-1qaa`) — tracking the stability and cleanup pass
across `mb-wsly`, `mb-i070`, `mb-i2i1`, `mb-3u8i`, and `mb-1apq` (23 focused beads
mapped in [Shortcomings Catalog](#shortcomings-catalog); absorbs the remaining open
scope of `mb-71qm` from `origin/codex/operational-logging-plan`).

## Overview

On 2026-12-23, the installed CLI (`metab 0.18.0`, reading up to `CATALOG_SCHEMA = 5`)
opened a `jlevy/metabrowser` pull-request catalog
(`sources/<slug>/pulls/catalog.sqlite3`) that a newer development build
(`CATALOG_SCHEMA = 8`) had upgraded in place.
The backend correctly refused to overwrite the newer catalog and returned
`last_refresh.outcome = "newer_cache"` with an actionable `last_refresh.message` naming
the schema versions and the `cache-clear` command.
Every downstream layer then hid that diagnosis from the reader:

- The Pulls tab fell back to `"Could not refresh the list."` with no `Details` button
  and no way to inspect the event log from the browser.
- `pulls-panel.js` kept retrying every freshness window indefinitely (131 failed jobs in
  the running server’s event log) while offering a `Retry` button that could never
  succeed.
- `metab --doctor` and the macOS app’s **Help > Check Setup…** reported `cache: ok`
  because `cli/doctor.py` inspects only top-level `layout.yml` and `config.yml`, not
  per-repository catalogs or `recent-targets.yml`.

This plan rolls up the fixes as one systematic stability and cleanup pass: complete,
enforced reader-safe copy across every GitHub and folder surface; consistent in-page
`Details` backed by truthful event-log writer health; real retry/pause/reset behavior;
cache-wide CLI-vs-data compatibility detection in Doctor and `metab --cache-list`; and
reconciled documentation and plan-spec statuses.

## Goals

- Map every reachable backend refresh-failure outcome to explicit, reader-safe copy that
  follows [Reader Messages](../../../design-system-messages.md) and passes
  `tests/test_reader_messages.py`, backed by a structural exhaustiveness guard so new
  outcomes cannot silently fall back to generic text.
- Offer a consistent in-page `Details` disclosure on operational status failures, backed
  by `static/event-reports.js#showDetails` and a truthful event-log writer health
  snapshot.
- Stop pointless background polling on non-transient catalog refusals (`newer_cache`,
  `unknown_cache`, `cache_unwritable`) and replace dead-end `Retry` buttons with a real
  in-UI remedy (upgrade guidance or reset via `POST /api/plugin/github/cache-clear`).
- Detect when the running `metab` CLI is older than any cached repository catalog or
  persisted state file on disk in `metab --doctor` (and automatically in macOS **Help >
  Check Setup…**) and in `metab --cache-list`.
- Use non-optional internal contracts (discriminated unions and total policy maps) so
  missed callers fail `tsc` or BasedPyright instead of silently degrading; keep
  deserialization tolerance strictly at the on-disk boundary for older persisted data.
- Enforce consistency through five structural (“correctness by construction”) gates:
  Python ↔ JS outcome vocabulary parity, an AST ban on `last_refresh.message` in UI
  views, self-discovering notice CSS/use-site checks, a self-discovering versioned-store
  registry for Doctor, and real-backend envelope validation in JS sessions.
- Keep tests and goldens concise, non-duplicated, and high-signal under
  `general-testing-rules` and `golden-testing-guidelines`.
- Bring architecture docs, debugging guides, `TODO.md`, `docs/project/README.md`, and
  prior plan specs into agreement with the codebase, enforced by
  `tests/test_docs_discipline.py`.

## Non-Goals

- Adding a second log store, remote telemetry, or a separate diagnostics dashboard.
  The canonical JSONL event log and `static/event-reports.js` remain the single evidence
  store.
- Weakening [Reader Messages](../../../design-system-messages.md) or the `MECHANICS`
  regex in `tests/test_reader_messages.py`. Inline reader sentences never mention
  `"cache"`, `"schema version"`, internal file paths, or raw CLI commands; diagnostic
  detail stays in route JSON, the event log, the `Details` panel, and Doctor output.
- Bumping the top-level repository cache format (`layout.yml`, `f04`).
- Changing `apps/macos/metab-contract.toml` without updating
  `tests/golden/app-contract.txt` and adding an `- **App contract:**` changelog fragment
  in the same change.
- Rewriting `pull_catalog.py` storage format unless the open question on schema-keyed
  catalog filenames is explicitly approved.

## Background

Several prior efforts laid strong foundations that drifted apart or stopped short of
full surface adoption:

- **Reader messages and mechanical gate (`mb-wsly`).**
  [Reader Messages](../../../design-system-messages.md) and
  `tests/test_reader_messages.py` keep inline copy concise and free of internals.
  `builtin_plugins/github/copy.js` (`REFRESH_FAILURES`) defines fixed sentences for
  eight Pulls failure outcomes (`rate_limited`, `not_found_or_private`, `gh_missing`,
  `gh_too_old`, `not_logged_in`, `network_error`, `github_unavailable`,
  `cache_unwritable`), but omits `newer_cache`, `unknown_cache`, and `account_changed`.
  Those three collapse to generic `"Could not refresh..."` fallback text across
  `pulls-panel.js`, `pull-page.js`, and `pull-files-tree.js` (pinned in
  `tests/golden/cli-ui-github-pulls-panel.tryscript.md`).
- **Structured event log and `Details` (`plan-2026-11-19-structured-event-log.md`,
  `mb-i2i1`, `mb-9zp5`).** `static/event-reports.js` (`showDetails` and `detailLines`)
  already renders `group.message` from `/api/event-log/failures`, including
  `newer_cache`’s exact schema mismatch and `cache-clear` command.
  However, `pull-page.js` is the only UI caller of `mb.eventReports.showDetails`.
- **Shared operational status (`mb-fos2`).** `static/plugin-sdk-views.js`
  (`mountOperationalStatus`) renders `#nav-operational-status` with one button or one
  external link and no `Details` disclosure slot.
  Three surfaces remain misaligned on `origin/main`:
  - `pulls-panel.js` discards `last_refresh.at` in `refreshFailure` (needed to bound the
    `since`/`until` failure window) and omits `newer_cache`, `unknown_cache`, and
    `cache_unwritable` from `WATCH_PAUSED`.
  - `pulls-page.js` (the `/pulls` wide-row page) ignores `model.operation`,
    `model.connection.text`, and `model.advisory` completely.
  - `builtin_plugins/folder/repo-pulse-panel.js` and `contributors-model.js` check a
    mismatched `NOTICE_FAILURE_OUTCOMES` set (`failed`, `offline`, `timed_out`,
    `rate_limited`) instead of GitHub’s actual `PullRefreshStamp.outcome` values, and
    leak raw `last_refresh.message` into `.notice` boxes instead of using fixed reader
    copy and `Details`.
- **Unmerged Dec 2 operational-logging draft (`mb-71qm`).**
  `docs/project/specs/active/plan-2026-12-02-operational-logging-and-status.md` sits on
  unmerged branch `origin/codex/operational-logging-plan` (`89ec57d24ac5`). Its Pulls
  operational-status (`mb-fos2`) and bounded request-lifecycle (`mb-2168`) inputs are
  already in place; its truthful event-log writer health snapshot (distinguishing
  explicit opt-out, paused/unwritable sink, and readable saved segments) remains open.
- **Fragmented CLI-vs-data compatibility detection.** Four on-disk formats detect newer
  writers independently: `layout.yml` (`f04` in `cache/layout.py`), `config.yml`
  (`f01`), `recent-targets.yml` (`mf01` in `recent_targets.py`), and `catalog.sqlite3`
  (`CATALOG_SCHEMA = 8` in `builtin_plugins/github/pull_catalog.py`). There is no
  unified check: `cli/doctor.py` (`cache_check`, `config_check`) checks only top-level
  `layout.yml` and `config.yml`, missing every `sources/*/pulls/catalog.sqlite3` and
  `recent-targets.yml`. Local server startup runs no format preflight, and
  `/api/identity` carries no CLI or schema compatibility fields.
- **WAL header lag on cold open.** On `catalog.sqlite3`, `_inspect_catalog_header`
  checks SQLite file header bytes `header[60:64]` before WAL replay.
  After an upgrade that has not yet checkpointed, `header[60:64]` can report an earlier
  schema number (for example, `6`) while `PRAGMA user_version` in the WAL is already
  `8`.

## Design

### Approach

Deliver the fixes in three independent, ordered layers—error surfacing first, then
recovery and truthful logging health, then cache-wide CLI compatibility detection—so
opaque failures disappear immediately before adding Doctor scanning and recovery
controls.

### Components

1. **Closed `RefreshOutcome` and total outcome policy map (`pull_record.py`,
   `gh_lists.py`, shared JS outcome policy module).** Narrow `PullRefreshStamp.outcome`
   from the loose regex `^[a-z_]{1,40}$` to a closed `Literal[...]` (keeping lenient
   admission strictly when reading historical on-disk stamps).
   Replace `refreshFailureText` and the four ad hoc JS sets (`NOTICE_FAILURE_OUTCOMES`
   ×2, `AUTO_HOLD_OUTCOMES`, `REPO_METADATA_AUTO_HOLD`, `CONTRIBUTORS_AUTO_HOLD`) with
   one total `Record<RefreshFailureOutcome, OutcomePolicy>` declaring
   `{ text, autoPause, action, offerDetails }` with zero optional keys, consumed by both
   `github/` and `folder/` surfaces.
   Map `newer_cache`, `unknown_cache`, and `account_changed` to reader-safe wording
   matching `pull-page.js` (for example, “Saved GitHub data was written by a newer
   version of Metabrowser.”, avoiding `"cache"` and `"schema version"`).

2. **Consistent operational status and surface alignment
   (`builtin_plugins/github/pulls-panel.js`, `pulls-page.js`,
   `builtin_plugins/folder/repo-pulse-panel.js`, `contributors-model.js`).**
   - Derive `WATCH_PAUSED` in `pulls-panel.js` directly from `OutcomePolicy.autoPause`
     (stopping background polling on `newer_cache`, `unknown_cache`, and
     `cache_unwritable`).
   - Preserve `last_refresh.at` on `refreshFailure`’s return value so `Details` queries
     the matching `since`/`until` failure window.
   - Render `model.operation`, `model.connection.text`, and `model.advisory` on `/pulls`
     (`pulls-page.js`).
   - Update `repo-pulse-panel.js` and `contributors-model.js` to consume the shared
     total outcome policy instead of mismatched local outcome sets, stop rendering raw
     `last_refresh.message` in `.notice` boxes, and route failure detail to `Details`.
   - Ensure `pull-files-view.js` places `role="alert"` or `role="status"` on its
     `.notice` box consistently with sibling views.

3. **Mandatory `OperationalStatus` discriminated union and `Details`
   (`static/plugin-sdk-views.js`, `static/types.d.ts`, `static/styles.css`).** Replace
   optional fields on `OperationalStatus` with a strict discriminated union: `"working"`
   carries `{ state: "working", text }`, and `"paused" | "degraded" | "failed"` require
   a non-null `details: MetabrowserEventDetailsQuery` (always offering `Details`,
   including `rate_limited`, removing the `details?: ...` / `| null` escape hatch).
   Have `mountOperationalStatus` own the `Details` toggle and disclosure panel wired to
   `mb.eventReports.showDetails` (loading the on-demand `event-reports` bundle on click,
   mirroring `pull-page.js`). Upgrade every caller (`pulls-panel.js`, `pulls-page.js`,
   `source-ref-selector.js`) and bump `PLUGIN_SDK_VERSION` across every built-in
   manifest in the same commit (`AGENTS.md`). Preserve focus restoration when actions
   hide, keep narrow-pane wrapping clean, and update the `shell.operational-status`
   parity session and golden.

4. **Five structural (“correctness by construction”) gates.**
   - **Python ↔ JS outcome vocabulary parity:** assert
     `set(backend RefreshOutcome) == set(JS policy registry)` and verify every outcome
     string referenced in JS exists in Python’s canonical enum (making invented names
     like `"offline"` or `"timed_out"` fail CI).
   - **AST ban on `last_refresh.message` in UI views:** extend
     `tests/dom/reader-message-literals.mjs` and `tests/test_reader_messages.py` (with a
     planted-violation negative probe) to forbid reading `.message` off `last_refresh` /
     `lastRefresh` / `ghLast` / refresh-stamp bindings outside `console.*` and
     diagnostic log viewers (`event-reports.js`, `event-log-views.js`).
   - **Self-discovering notice style gate:** update `tests/test_notice_style.py` to scan
     `builtin_plugins/**/*.css` (fixing the `*/styles.css` blind spot that missed
     `pulse.css` and `contributors.css`) and auto-discover `.notice` use sites instead
     of a stale hand-maintained `USE_SITE_CLASSES` tuple.
   - **Self-discovering versioned-store registry for Doctor:** register every persisted
     versioned store (`layout.yml`, `config.yml`, `recent-targets.yml`,
     `sources/*/pulls/catalog.sqlite3`, and any future store) in a required
     `VersionedStore` compatibility registry iterated by `cli/doctor.py` and
     `cli/cache_maintenance.py`, backed by a Python AST gate scanning
     `PRAGMA user_version`, `*_SCHEMA`, `FORMAT_HISTORY`, and `Future*FormatError` /
     `Newer*Error`.
   - **Real-backend envelope validation in JS sessions:** follow
     `tests/test_event_reports_session.py`’s bidirectional cross-boundary pattern so
     `repo-pulse-session.js` and `contributors-session.js` consume server-produced or
     Pydantic-validated envelopes rather than hand-invented fake outcomes.

5. **In-UI reset action for `newer_cache` and `unknown_cache` (`mb-8vkr`).** Replace the
   dead-end `Retry` button on `newer_cache` and `unknown_cache` with a real in-UI
   recovery action (for example, `Reset saved data`, avoiding `"cache"` per `MECHANICS`)
   that calls the existing `POST /api/plugin/github/cache-clear` endpoint and starts a
   fresh fetch, paired with the `Details` disclosure so operators can see whether
   upgrading `metab` or resetting the repository’s saved data is preferable.

6. **Truthful event-log writer health snapshot (`mb-71qm` carry-over).** Update
   `event_log.py`, `event_log_route.py`, `event_log_reports.py`, and
   `static/event-reports.js` to separate recording policy (enabled vs.
   explicit opt-out vs.
   self-observation), live writer health (writing vs.
   paused/unwritable), and readable saved segments.
   Have `Details` read current health when opened rather than trusting the initial
   bootstrap flag.

7. **Cache-wide CLI-vs-data compatibility detection (`mb-55hm`).**
   - Register all `<cache>/sources/*/pulls/catalog.sqlite3` (read-only, WAL-aware via
     `catalog_refusal` / `PRAGMA user_version` in addition to `header[60:64]`) and
     `recent-targets.yml` (`NewerFormatError`) in the `VersionedStore` compatibility
     registry iterated by `cli/doctor.py` (`cache_check`, `config_check`), reporting
     incompatible repository count/names, found vs.
     supported schema versions, and an explicit upgrade or per-repo `cache-clear`
     remedy.
   - Checkpoint the WAL passively after `_upgrade` in
     `builtin_plugins/github/pull_catalog.py` so `header[60:64]` matches
     `PRAGMA user_version`.
   - Surface the same per-source compatibility status in `metab --cache-list`
     (`cli/cache_maintenance.py`).
   - Because `apps/macos/Sources/Metabrowser/CheckSetupPane.swift` and
     `DoctorReport.swift` dynamically render every `checks` row from
     `metab --doctor --json`, Doctor findings appear automatically in macOS **Help >
     Check Setup…**.

### Optionals Removal Map

Internal contracts stay strict, total, and updated together in one commit (`AGENTS.md`).
Deserialization tolerance applies only at the on-disk / older-CLI boundary
(`catalog.sqlite3` v1–v7, `layout.yml` `f01`–`f03`, historical `PullRefreshStamp` rows,
and `DoctorReport.swift` reading `metab` binaries down to `minimumRelease`).

| Internal Contract | Current Loose / Optional Form | Target Strict / Required Form | Bead |
| --- | --- | --- | --- |
| `OperationalStatus` (`static/types.d.ts`) | Flat object with optional `retrying?: boolean` and no `details` | Discriminated union: `"working"` carries `{ state: "working", text }`; `"paused" \| "degraded" \| "failed"` require `busy`, `retrying`, `action`, and non-null `details: MetabrowserEventDetailsQuery` (with `PLUGIN_SDK_VERSION` bump) | `mb-9yfn` |
| `OperationalStatus["action"]` (`static/types.d.ts`) | `{ label, disabled, href?: string } \| null` | `{ kind: "button", label, disabled } \| { kind: "link", label, href } \| null` | `mb-9yfn` |
| `MetabrowserEventDetailsQuery` (`static/types.d.ts`) | All three `client?:`, `since?:`, `until?:` optional | Required `{ client: string \| null, since: string \| null, until: string \| null }` built by shared `failureDetailsQuery()` | `mb-9yfn` |
| `MetabrowserEventDetails` (`static/types.d.ts`) | Optional `reason?: string \| null` | Discriminated `"off"` variant requiring `reason: string \| null` | `mb-9yfn`, `mb-71qm` |
| `PullRefreshStamp.outcome` (`pull_record.py`) | Loose regex `^[a-z_]{1,40}$` | Closed `Literal[...]` `RefreshOutcome` (lenient only on historical on-disk read) | `mb-k2ak` |
| `OutcomePolicy` (`copy.js` / shared module) | Partial lookup table, silent fallback, and four ad hoc `Set`s | Total `Record<RefreshFailureOutcome, OutcomePolicy>` with required `{ text, autoPause, action, offerDetails }` | `mb-1b8i` |
| View failure models (`pulls-panel.js`, `pull-files-tree.js`, `pull-page.js`) | Scattered optional `help?:`, `retrying?:`, `refreshing?:`, `failureHelp?:` | Unified required `RefreshFailureModel` carrying `outcome`, `at`, `text`, `autoPause`, `action`, and `details` | `mb-9yfn`, `mb-w34o` |
| Doctor compatibility checks (`cli/doctor.py`) | Ad hoc calls to `check_layout_format` and `read_config` | Required `VersionedStore` compatibility registry enforced by AST gate | `mb-55hm` |

### Shortcomings Catalog

| ID | Area | Shortcoming | Bead | Phase |
| --- | --- | --- | --- | --- |
| S1 | Backend outcomes | `PullRefreshStamp.outcome` accepts any `^[a-z_]{1,40}$`; `pulls.py` does not remap `GhServerError` to `github_unavailable` | `mb-k2ak` | 1 |
| S2 | Shared copy | `newer_cache`, `unknown_cache`, and `account_changed` missing from `copy.js`; four ad hoc JS outcome sets drift from backend | `mb-1b8i` | 1 |
| S3 | Operational status | `OperationalStatus` lacks mandatory `details`; `mountOperationalStatus` cannot open `Details`; `pulls-panel.js` drops `last_refresh.at` | `mb-9yfn` | 1 |
| S4 | Pulls polling | `WATCH_PAUSED` omits `newer_cache`, `unknown_cache`, and `cache_unwritable`, retrying forever (131 failed jobs observed) | `mb-3it7` | 1 |
| S5 | `/pulls` page | `pulls-page.js` drops `model.operation`, `model.connection.text`, and `model.advisory` completely | `mb-nose` | 1 |
| S6 | Pulse / Contributors | Mismatched `NOTICE_FAILURE_OUTCOMES`, raw `last_refresh.message` leaked into `.notice`, suppressed when stale data exists | `mb-cu33` | 1 |
| S7 | GitHub views | `pull-files-view.js` missing `role`; `stack-page.js` lacks shared copy/`Details`; `row-readiness.js` ignores `scan.outcome`; `pull-page.js` conflates `status_unavailable` | `mb-w34o` | 1 |
| S8 | Reader-message gate | `reader-message-literals.mjs` catches `.message` only on caught errors, missing `last_refresh.message` data reads | `mb-f4r8` | 1 |
| S9 | Notice-style gate | `test_notice_style.py` globs only `*/styles.css` (missing `pulse.css`, `contributors.css`) and uses hand-maintained `USE_SITE_CLASSES` | `mb-qkui` | 1 |
| S10a | Pulls tests / goldens | 200-line JSON failure dump, ~400-line triple-duplication in `test_github_pulls_panel_session.py`, 2,809-line monolithic `github-pulls-panel-session.js` | `mb-zpkk` | 1 |
| S10b | Pulse / Contributors tests | Hand-crafted fake-outcome mocks and golden-mirror field assertions in `test_repo_pulse_session.py` / `test_contributors_session.py` | `mb-z377` | 1 |
| S11 | Recovery action | No in-UI remedy for `newer_cache` / `unknown_cache` using existing `POST /api/plugin/github/cache-clear` | `mb-8vkr` | 2 |
| S12 | Writer health | Event-log bootstrap boolean conflates explicit opt-out, paused live writer, and readable saved segments (Dec 2 draft) | `mb-71qm` | 2 |
| S13 | Shell freshness | `source-freshness.js` reports `source:refresh` waits but exposes no `Details` button on failure or late wait | `mb-3hm4` | 2 |
| S14 | macOS reader copy | Swift alerts/status views (`FolderPage.swift`, `OpenFilePlan.swift`, `OpenFileDownloads.swift`, `DownloadCoordinator.swift`, `StatusView.swift`) unscanned | `mb-dhiw` | 2 |
| S15 | Reader-message AST | Exception-text check identifies receivers by name rather than type | `mb-q9ar` | 2 |
| S16 | Doctor / Check Setup | `cli/doctor.py` checks only top-level `layout.yml` and `config.yml`, missing `sources/*/pulls/catalog.sqlite3` and `recent-targets.yml` | `mb-55hm` | 3 |
| S17 | WAL header lag | `_inspect_catalog_header` reads `header[60:64]`, lagging behind `PRAGMA user_version` in uncheckpointed WAL after `_upgrade` | `mb-3x5l` | 3 |
| S18 | Cache list CLI | `metab --cache-list` reports `ok` for sources whose `catalog.sqlite3` exceeds the running CLI’s schema | `mb-26t0` | 3 |
| S19 | Silent format swallows | `config_file.py` fast path, `serve.py` `record_quietly`, `checkout_store.py`/`checkout.py`, and `event_log_route.py` (`v != 1`) swallow format mismatches | `mb-g167` | 3 |
| S20 | macOS cache probe | `RepositoryCache.swift` collapses HTTP 409 `future_format` into `.unknown` and prompts to clone | `mb-p5mw` | 3 |
| S21 | Doctor tests / goldens | `cli-doctor.tryscript.md` is 76% self-duplicated; `test_doctor.py` restates static prose | `mb-y73h` | 3 |
| S22 | Docs reconciliation | `design-system-messages.md`, `design-system.md`, `arch-plugin-github.md`, and `arch-object-model.md` drift from current behavior | `mb-apd0` | 1–3 |

### API Changes

- **Breaking internal SDK tightening (`static/types.d.ts`, `PLUGIN_SDK_VERSION`):** make
  `OperationalStatus` a strict discriminated union with mandatory non-null `details` on
  `"paused" | "degraded" | "failed"`, bump `PLUGIN_SDK_VERSION`, and update every
  built-in manifest and caller in the same commit (`AGENTS.md`).
- **Additive writer health fields (`/api/event-log` and `EVENT_REPORTS` settings):**
  report recording policy and live writer state separately while preserving the route’s
  existing filesystem `state` field.
- **Doctor JSON (`metab --doctor --json`):** enrich `cache` and `config` check
  `details`, `state`, and `remedy` entries (wire-compatible with `DoctorReport.swift`;
  update `tests/golden/app-contract.txt` and `changelog.d/` if contract goldens shift).
- **No new HTTP route required** for Phase 1 or Phase 3;
  `POST /api/plugin/github/cache-clear` already exists for Phase 2 (`mb-8vkr`).

## Implementation Plan

### Phase 1: Error Surfacing, Mandatory `Details`, Outcome Registry, and Test Cleanups

- [ ] (`mb-k2ak`) Narrow `PullRefreshStamp.outcome` to a closed `Literal[...]`
  `RefreshOutcome` (lenient only when reading historical on-disk stamps) and remap
  `GhServerError` to `github_unavailable` across `pulls.py` and sibling refresh writers.
- [ ] (`mb-1b8i`) Replace `refreshFailureText` and the four ad hoc JS outcome sets with
  one total `Record<RefreshFailureOutcome, OutcomePolicy>`
  (`{ text, autoPause, action, offerDetails }`, zero optional keys), mapping
  `newer_cache`, `unknown_cache`, and `account_changed` to reader-safe copy, and add the
  Python ↔ JS outcome-vocabulary parity gate.
- [ ] (`mb-f4r8`) Add the AST ban on `last_refresh.message` reads (with planted negative
  probe) to `tests/dom/reader-message-literals.mjs` and `tests/test_reader_messages.py`.
- [ ] (`mb-qkui`) Make `tests/test_notice_style.py` glob `builtin_plugins/**/*.css` and
  auto-discover `.notice` use sites from JS/HTML.
- [ ] (`mb-9yfn`) Tighten `OperationalStatus` (`action`, `retrying`, mandatory non-null
  `details`), `MetabrowserEventDetailsQuery`, `MetabrowserEventDetails`, and unified
  `RefreshFailureModel` to remove internal optionals; make `mountOperationalStatus` own
  `Details`; bump `PLUGIN_SDK_VERSION` across every built-in manifest and upgrade all
  callers (`pulls-panel.js`, `pulls-page.js`, `source-ref-selector.js`) in one commit;
  preserve `last_refresh.at` in `pulls-panel.js#refreshFailure`.
- [ ] (`mb-3it7`) Derive `WATCH_PAUSED` in `pulls-panel.js` directly from
  `OutcomePolicy.autoPause` so background polling stops on `newer_cache`,
  `unknown_cache`, and `cache_unwritable`.
- [ ] (`mb-nose`) Mount `mountOperationalStatus` (with mandatory `Details`) and advisory
  rendering on `/pulls` (`pulls-page.js`).
- [ ] (`mb-cu33`) Migrate `repo-pulse-panel.js` and `contributors-model.js` onto the
  shared total `OutcomePolicy`, delete duplicate local sets, stop leaking raw
  `last_refresh.message`, and route diagnostic detail to `Details`.
- [ ] (`mb-w34o`) Add `role` to `.notice.github-pull-files-notice`
  (`pull-files-view.js`), align `pull-files-tree.js` and `stack-page.js` on shared copy
  and `Details`, surface non-ok `scan.outcome` in `row-readiness.js`, and distinguish
  `status_unavailable === "newer_cache"` in `pull-page.js`.
- [ ] (`mb-zpkk`) Replace the 200-line JSON failure dump in
  `cli-ui-github-pulls-panel.tryscript.md` with a compact 1-line-per-outcome table;
  generalize `tests/dom/github-setup-guidance-behavior.js` into a cross-surface
  error-contract matrix across all six surfaces using real backend envelopes; remove the
  ~400-line triple-duplication in `test_github_pulls_panel_session.py`; and shard
  `github-pulls-panel-session.js` by concern (dropping the `--part 2` V8-regex split).
- [ ] (`mb-z377`) Validate `repo-pulse-session.js` and `contributors-session.js`
  envelopes against real backend models (removing hand-crafted fake-outcome mocks) and
  replace golden-mirror checks in `test_repo_pulse_session.py` /
  `test_contributors_session.py` with focused semantic invariants.

### Phase 2: In-UI Recovery, Truthful Logging Health, and Cross-Platform Hygiene

- [ ] (`mb-8vkr`) Replace the non-functional `Retry` action on `newer_cache` and
  `unknown_cache` with a reader-safe in-UI reset action calling
  `POST /api/plugin/github/cache-clear` and re-fetching, keeping `Details` accessible
  and `tests/test_reader_messages.py` clean.
- [ ] (`mb-71qm`) Implement the truthful event-log writer health snapshot in
  `event_log.py`, `event_log_route.py`, `event_log_reports.py`, and
  `static/event-reports.js`, querying current health when `Details` opens.
- [ ] (`mb-3hm4`) Wire event-log `Details` disclosure into `source-freshness.js` for
  mirror refresh failures and late `source:refresh` waits.
- [ ] (`mb-dhiw`) Audit macOS Swift reader messages (`FolderPage.swift`,
  `OpenFilePlan.swift`, `OpenFileDownloads.swift`, `DownloadCoordinator.swift`,
  `StatusView.swift`).
- [ ] (`mb-q9ar`) Tighten `tests/test_reader_messages.py` exception-text detection by
  type rather than receiver name.

### Phase 3: Self-Discovering Doctor Compatibility Registry and Golden Cleanup

- [ ] (`mb-55hm`) Add a required `VersionedStore` compatibility registry iterated by
  `cli/doctor.py` and `cli/cache_maintenance.py`, backed by a Python AST gate scanning
  `PRAGMA user_version`, `*_SCHEMA`, `FORMAT_HISTORY`, and `Future*FormatError` /
  `Newer*Error`; register `sources/*/pulls/catalog.sqlite3` (read-only, WAL-aware) and
  `recent-targets.yml`.
- [ ] (`mb-3x5l`) Checkpoint SQLite WAL passively after `_upgrade` in
  `builtin_plugins/github/pull_catalog.py` so `header[60:64]` matches
  `PRAGMA user_version`.
- [ ] (`mb-26t0`) Surface per-source catalog schema compatibility diagnostics in
  `metab --cache-list` (`cli/cache_maintenance.py`).
- [ ] (`mb-g167`) Stop silently swallowing future-format errors in `config_file.py`
  (non-portable fast path), `cli/serve.py` (`record_quietly`), `checkout_store.py` /
  `github/checkout.py`, and `event_log_route.py` (`v != 1` skipped lines).
- [ ] (`mb-p5mw`) Handle HTTP 409 `future_format` explicitly in macOS
  `RepositoryCache.swift`, pointing to **Help > Check Setup…**.
- [ ] (`mb-y73h`) Deduplicate `tests/golden/cli-doctor.tryscript.md` (~450 lines saved)
  by keeping one full text and one full JSON golden and slicing error variants with `jq`
  / `grep`, and trim static-prose restatements from `tests/test_doctor.py`.
- [ ] (`mb-apd0`) Reconcile `docs/design-system-messages.md`, `docs/design-system.md`,
  `docs/dev-realtime-debugging.md`, `docs/project/architecture/arch-plugin-github.md`,
  `docs/project/architecture/arch-repository-cache.md`, and
  `docs/project/architecture/arch-object-model.md`.
- [ ] Verify macOS **Help > Check Setup…** rendering (`CheckSetupPane.swift`,
  `DoctorReport.swift`) and update `tests/golden/app-contract.txt` if changed.

## Testing Strategy

Follow `general-testing-rules` and `golden-testing-guidelines` with a clean split:
compact goldens own full traces, pytest modules own semantic invariants and
cross-boundary fidelity, and the five structural gates enforce correctness by
construction with planted negative probes.

- **Structural gates (with negative probes):** `tests/test_reader_messages.py`
  (including the `last_refresh.message` AST ban), `tests/test_notice_style.py`
  (self-discovering `builtin_plugins/**/*.css` and `.notice` use sites), Python ↔ JS
  outcome-vocabulary parity, Doctor `VersionedStore` AST coverage, and
  `tests/test_docs_discipline.py`.
- **Cross-surface error-contract matrix:** generalized
  `tests/dom/github-setup-guidance-behavior.js` testing every canonical backend
  `RefreshOutcome` across `pulls-panel.js`, `pulls-page.js`, `pull-page.js`,
  `pull-files-tree.js`, `repo-pulse-panel.js`, and `contributors-model.js` against real
  recorded server envelopes.
- **Compact sharded goldens and cross-boundary sessions:**
  `tests/test_github_pulls_panel_session.py` (`cli-ui-github-pulls-panel.tryscript.md`,
  1-line-per-outcome failure table, sharded JS sessions without `--part 2`),
  `tests/test_github_pulls_page_session.py` (`cli-ui-github-pulls-page.tryscript.md`),
  `tests/test_event_reports_session.py` (`cli-ui-event-reports.tryscript.md`),
  `tests/test_repo_pulse_session.py`, and `tests/test_contributors_session.py`
  (real-backend envelope validation, invariant-only pytest assertions).
- **Doctor, cache CLI, and app contract:** `tests/test_doctor.py` (unit boundaries,
  trimmed static prose) + sliced `cli-doctor.tryscript.md`, `tests/test_cache_cli.py`,
  `tests/test_github_pull_list.py` (WAL upgrade + header checkpoint), and
  `tests/test_macos_app_pins.py` (`app-contract.txt`), plus Swift tests for
  `DoctorReport` if contract fields change.
- **Handoff gate:** `make verify` for each implementation PR boundary.

## Rollout Plan

Ship Phase 1 first to eliminate opaque refresh failures, repeating `newer_cache` jobs,
and missing `Details` on Pulls surfaces.
Ship Phase 2 and Phase 3 independently in focused PRs.
Include a user-visible changelog fragment in `changelog.d/` for each observable change
(and an `- **App contract:**` fragment if `app-contract.txt` moves).

## Open Questions

- Should `catalog.sqlite3` move to schema-keyed filenames
  (`pulls/catalog-v{CATALOG_SCHEMA}.sqlite3` with copy-on-upgrade) so concurrent dev
  worktrees and older released `metab` builds stop colliding on one SQLite file in
  place, or remain in-place with clear `newer_cache` surfacing and Doctor detection?
- When one or more cached repository catalogs exceed the running CLI’s `CATALOG_SCHEMA`
  while the cache root itself is writable and valid, should `metab --doctor` report
  `warning` (exit 0, partial capability degraded) or `problem` (exit 1)?
- Should the in-UI reset action (`mb-8vkr`) call `POST /api/plugin/github/cache-clear`
  immediately on click or ask for one confirmation first?

## References

- [Reader Messages](../../../design-system-messages.md)
- [Design System](../../../design-system.md)
- [Real-Time Debugging](../../../dev-realtime-debugging.md)
- [Structured Event Log Plan](plan-2026-11-19-structured-event-log.md)
- [Setup, Doctor, and Agent Troubleshooting Plan](../done/plan-2026-11-30-setup-doctor-and-agent-troubleshooting.md)
- [Local SQLite WAL and Hybrid Blob Cache Plan](../done/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md)
- [GitHub Plugin Architecture](../../architecture/arch-plugin-github.md)
- [GitHub Plugin Interface Architecture](../../architecture/arch-plugin-github-interface.md)
- [Repository Cache Architecture](../../architecture/arch-repository-cache.md)
- [Parity Registry](../../architecture/arch-parity-registry.md)
- [App Contract Architecture](../../architecture/arch-app-contract.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
