# Plan: Retire Changelog Fragments and Needless Repository Ceremony

**Date:** 2026-12-26

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Implemented across a two-layer pull request stack (epic `mb-solg`; Phase 1:
`mb-rxm8`, `mb-0vkr`, `mb-ovf7`; Phase 2: `mb-hiuu`, `mb-i0rj`, `mb-dbue`, `mb-p6wg`;
`mb-u1df` stays open for its remaining `branch_on_origin` SDK cleanup).
All three Open Questions were settled on 2026-12-26 as recommended.

## Overview

Metabrowser accumulated process machinery to solve specific problems at earlier points
in the project, most visibly the per-PR changelog fragment queues (`changelog.d/` and
`apps/macos/changelog.d/`). An audit of `origin/main` shows that the fragment queues now
produce worse release notes than release-time synthesis while adding substantial
per-change and per-release ceremony, and several adjacent checks and index files suffer
from the same pattern: duplicated maintenance whose stated purpose no longer holds.

This plan retires both changelog fragment queues in favor of **judgment-based
release-time synthesis** from Git history, shipped diffs, and `tbd` beads; replaces the
one load-bearing automated check currently coupled to fragments (the macOS app-contract
version gate) with a stronger, direct comparison against the previous release tag; and
cleans up six concrete pockets of redundant repository ceremony found in the broader
audit while preserving every real security, parity, contract, and supply-chain gate.

## Goals

- **Zero per-PR changelog ceremony and zero merge conflicts:** Feature and fix pull
  requests never touch `CHANGELOG.md` and never create throwaway fragment files.
- **Better, delta-focused release notes:** Each CLI (`v*`) and macOS (`macos-v*`)
  release gets one clean, concise, grouped, human- and agent-friendly release
  description drafted at release time from `<prev-tag>..HEAD` and referenced beads,
  following `tbd guidelines release-notes-guidelines`.
- **Stronger app-contract version enforcement:** Enforce minor/major bumps for macOS app
  contract changes by comparing `declared_surface()` directly between the previous `v*`
  tag and `HEAD` at release validation time, rather than parsing prose markers from
  fragments and `CHANGELOG.md`.
- **Eliminate adjacent duplicated bookkeeping and arbitrary gates:** Single-source
  `make lint` and `make lint-check`, retire redundant roadmap/record prose indexes
  (`TODO.md` and 450 lines of hand-maintained dated-record summaries in
  `docs/project/README.md`), remove stale `tbd` shortcut forks, deduplicate the
  documentation footer check, and demote the brittle `220 KB` startup-script byte
  ceiling to an informational trend while keeping eager-tier isolation enforced.

## Non-Goals

This cleanup removes process ceremony, not engineering rigor.
The audit reviewed every repository gate and explicitly **keeps** the following:

- **Supply-chain security gates:** `devtools/check_supply_chain.py`, the 14-day cool-off
  policy, locked installs, and `devtools/check_distribution.py`.
- **CLI and functional UI parity:** `devtools/check_parity.py`,
  [the parity registry](../../architecture/arch-parity-registry.md), and
  `devtools/check_goldens.py`.
- **macOS app contract verification:** Source scanning, golden verification, copies
  verification, workflow path-filter checks, and `accepts` probing in
  `devtools/check_app_contract.py` (only its fragment prose-marker logic is replaced).
- **Public hygiene security scanning:** Banned tokens, private paths, private issue
  prefixes, dangling legacy doc names, stale plan markers in implementation source, and
  double-encoded UTF-8 checks in `devtools/public_hygiene.py`.
- **CI and release pipeline integrity:** `devtools/check_ci.py`, `devtools/ci_gate.py`,
  `devtools/pre_push.py`, and the immutable-tag, main-ancestry, artifact-manifest, and
  PyPI-idempotency invariants in `devtools/release_plan.py`.
- **Targeted product and packaging checks:** `devtools/check_tooltips.py`,
  `devtools/check_file_type_colors.py`, `devtools/check_plugin_deps.py`,
  `devtools/check_artifact_contracts.py`, `devtools/render_icon_catalog.py`,
  `devtools/source_naming.py`, and the eager-tier isolation check in
  `devtools/check_startup_scripts.py`.
- **Bead tracking:** `tbd` remains the single issue and task tracker.

## Background

### 1. Why `changelog.d/` Exists and Why It Fails in Practice

`changelog.d/` was introduced on 2026-11-18 in pull request #585 (bead `mb-a4fa`, under
the Fast CI effort) for one operational reason: every pull request used to prepend a
bullet to `## Unreleased` in `CHANGELOG.md`, so every merge to `main` conflicted with
every other open pull request and triggered fresh CI reruns.
Git’s `merge=union` driver worked locally, but GitHub’s server-side merge ignored it
(returning HTTP 409). One file per change avoided merge conflicts under the assumption
that every pull request had to pre-author its final changelog bullet.

History on `origin/main` (through commit `19312d51b`, past `v0.18.0`) shows four
problems with that assumption:

- **98.4% bead duplication:** Across 1,174 commits touching `changelog.d/` and
  `apps/macos/changelog.d/`, 485 unique fragment files were created and later deleted;
  477 of those 485 were named after bead IDs (`mb-xxxx.md`), duplicating work already
  recorded in `tbd`, commit messages, and pull requests.
- **Per-PR fragments contradict `release-notes-guidelines`:** Release notes describe the
  **aggregate delta** from the previous published release, not intermediate branch
  history. Among the 40 CLI fragments queued on `origin/main` after `v0.18.0`:
  - `mb-8vkr.md` and `mb-qh1j.md` describe adding **Reset saved data** for `newer_cache`
    errors across views, while `mb-9oao.md` (in the same unreleased queue) isolates
    per-version provider stores so builds no longer trigger `newer_cache` across
    versions; both `mb-qh1j.md` and `mb-9oao.md` also leaked bead IDs into fragment
    text.
  - `mb-4j6k.md` announces `18px` standard branch chips while `mb-dp8p.md` (five pull
    requests later, still unreleased) announces `20px` standard branch chips.
  - Repository Pulse and Activity span roughly 15 pull requests with separate fragments
    for creating, splitting (`mb-15ag.md`), renaming unreleased headings (`mb-0a0y.md`),
    and fixing a mount race in the unreleased tab (`mb-05s5.md`).
- **Good releases already discard raw assembly:** Release `0.16.0` was close to a raw
  `assemble` dump (roughly 40 flat bullets, including three separate bullets saying
  inline Markdown code is slightly smaller).
  Releases `0.17.0` and `0.18.0` read well only because release prep threw away the raw
  bullets and rewrote them into categorized user-facing summaries (`v0.18.0` commit
  `dfba356c3` collapsed 8 implementation-heavy fragments naming `LocalSqlitePool`,
  `CATALOG_SCHEMA = 4/5`, and CSS selectors into 6 curated bullets).
- **Extra release-time pull requests just to drain queues:** Because feature pull
  requests cannot edit `CHANGELOG.md` and release tags refuse non-empty queues, any late
  fix before tagging requires a separate folding pull request and full CI cycle.
  Release `0.17.0` took 6 release-prep and folding pull requests (#1057, #1068, #1072,
  #1096, #1104, #1112), including #1112 whose only diff was deleting
  `changelog.d/mb-mvn5.md` and copying 3 lines into `CHANGELOG.md`.
- **Disproportionate maintenance surface:** `devtools/changelog.py` (410 lines),
  `tests/test_changelog.py` (375 lines), plus special-case plumbing in `Makefile`,
  `devtools/lint.py`, `devtools/pre_push.py`, `devtools/ci_gate.py`,
  `devtools/public_hygiene.py`, `tests/test_docs_discipline.py`,
  `devtools/release_plan.py`, `devtools/release_check.py`,
  `apps/macos/scripts/ci-release-check.sh`, and `docs/agent-pull-request-workflows.md`.

### 2. Adjacent Ceremony Found Across the Repository

Auditing `Makefile`, `devtools/`, `tests/`, `docs/`, and `.tbd/` against
[Changing This Guidance](../../../../AGENTS.md#changing-this-guidance) and
`tbd guidelines general-eng-agent-principles` (“Add no ceremony without a named
benefit”) surfaced six concrete pockets of redundant or arbitrary ceremony:

| Area | Current state and evidence | Why it is needless ceremony |
| --- | --- | --- |
| `make lint` vs. `make lint-check` | [Makefile](../../../../Makefile) lists 12 serial commands in `lint:`, while [devtools/lint.py](../../../../devtools/lint.py) lists 13 parallel checks in `_check_commands()`. `make lint` already drifted and silently skips `render_icon_catalog --check` and `check_startup_scripts`. | Two hand-maintained copies of the same check list diverge silently. |
| `TODO.md` and prose record summaries in `docs/project/README.md` | Every effort is hand-summarized in beads/Linear, the spec’s `**Status:**` header, `TODO.md` (81 lines, including a frozen `0.18.0` version that violates the repo’s own versionless-doc rule), and `docs/project/README.md` (560 lines, 35.5 KB), gated by `test_project_index_reaches_every_record`. Already stale: `docs/project/README.md` still says Pulse Phase 3 (`mb-e54t`) is remaining after #1146/#1185/#1186 merged, calls `plan-2026-12-01-readme-demo-video-release-artifact.md` “a draft” after it shipped, and keeps superseded `plan-2026-11-16-fast-ci.md` in `specs/active/`. | Hand-maintained prose summaries of dated records duplicate beads and spec headers, drift immediately, and add merge conflicts to unrelated pull requests. |
| Stale local `tbd` shortcut forks (`docs/tbd/shortcuts/`) | `tbd docs status` reports all 8 forked shortcuts as `customized, stale` (originally forked in #219 on `tbd` 0.9/0.10 before upstream `tbd` pull request #316 shipped in v0.10/v0.11; tracked in open bead `mb-dbue`). Requires exclusion rules in `public_hygiene.py` and `test_docs_discipline.py`. | Forked copies freeze upstream improvements and force manual conflict merges on every `tbd` upgrade. |
| Duplicate `common-doc-guidelines.md` footer check | Checked in both `devtools/public_hygiene.py` (`find_documentation_findings`, requiring growing exemption lists) and `tests/test_docs_discipline.py` (`test_every_architecture_doc_carries_the_shared_footer`). | Two separate checks enforce one mechanical comment rule and mix doc formatting into the security/privacy hygiene scanner. |
| `220 KB` startup-script byte ceiling (`devtools/check_startup_scripts.py` and `performance-budgets.toml`) | Already questioned from first principles by the owner in `mb-p6wg` (2026-11-18). The comment log in `performance-budgets.toml` spans 110 lines documenting pull requests blocked over 17 to 500 bytes, deleting comments, and splitting `branch_on_origin` out of the SDK type (`mb-u1df`), even though `exp-084` measured `-0.7 ms` on 10 ms/100 Mbps, `0.01 ms/KB` parse, and no loopback gzip since H115 (and the macOS app sends ~630 KB uncompressed). | Hard-gating on 17 bytes of comments optimizes a weak proxy instead of first-paint latency; the structural eager-tier isolation check (`shell-startup-requests.js`) is the real invariant. |
| Minor doc and route-table drift | `AGENTS.md` still cites `--api` after the #1170 subcommand CLI cutover (`metab api`); `arch-views-models-routes.md` has a duplicate `sqlite` row, stale `--show`/`--api`/`--ref`/`--event-log` flags, and a giant hand-maintained prose paragraph listing every plugin hook already tracked in `arch-parity-registry.md` (checked separately by `tests/test_views_models_routes.py`). | Stale flags mislead agents, and hand-duplicating the plugin hook list across two checked architecture docs doubles every new-hook edit. |

## Design

### Approach

Apply three rules consistently across both phases:

1. **Synthesize release prose once, at release time.** Feature pull requests record
   code, tests, docs, commit messages, and bead updates.
   Nothing in a feature pull request pre-writes release notes.
   At release time, the agent exercises judgment over the full `<prev-tag>..HEAD` range
   to write clean, concise, grouped notes.
2. **Enforce release invariants from code and Git tags, not from prose markers.** A
   contract change between the previous `v*` tag and `HEAD` is an objective diff of
   `apps/macos/metab-contract.toml` and `tests/golden/app-contract-copies.txt`; checking
   it directly at release validation is stronger than grepping for `- **App contract:**`
   in fragment files.
3. **Single-source every list and check.** One check runner for `lint` and `lint-check`,
   one owner for doc-structure checks vs.
   public-hygiene checks, one durable index for architecture docs (and filesystem/tbd
   discovery for dated records), and upstream `tbd` shortcuts without stale forks.

### Components

#### 1. Release-Time Changelog Workflow (Replaces `changelog.d/` and `apps/macos/changelog.d/`)

- **During everyday development:**
  - Feature and fix pull requests never modify `CHANGELOG.md` and write no fragment
    file.
  - When a change carries a non-obvious breaking change, migration step, SDK bump, or
    security advisory (such as a GHSA identifier), record that note in the commit body,
    pull request description, or bead `close_reason` where the work already lives.
- **At release time (once, in the release-preparation pull request):**
  - **Inputs:**
    - `git log --first-parent <prev-tag>..HEAD` (exact ground truth of what ships in the
      release commit, anchored to `main`’s commit graph).
    - Path-scoped diffs for the build product being released: `src/`, `skills/`, and
      `docs/` for the Python CLI package (`v*`); `apps/macos/` for the native macOS app
      (`macos-v*`).
    - Referenced `tbd` beads (`tbd show <id1> <id2> ...`, using the `(mb-xxxx)` tags
      already present in commit subjects) whenever intent, caveats, or grouping context
      is helpful.
    - `python -m devtools.check_app_contract check-release --version X.Y.Z` to confirm
      whether the macOS app contract changed since the previous `v*` tag (and therefore
      whether a minor/major bump is required and worth noting).
  - **Authoring standard:** Apply `tbd guidelines release-notes-guidelines` with
    editorial judgment:
    - Describe the **aggregate user-visible difference** between the previous published
      tag and `HEAD`.
    - Consolidate multi-PR efforts (such as a multi-layer stack or an epic) into
      concise, scannable bullets written for both humans and agents (clear capability
      impact, exact command or SDK names in backticks, no internal class names or CSS
      selectors).
    - Group into clean sections that apply (`### Features`, `### Fixes`,
      `### Performance`, `### Guidelines and Content`, `### Documentation`), omitting
      empty sections.
    - Exclude unreleased regressions (bugs introduced and fixed since `<prev-tag>`),
      intermediate renames, and purely internal test/CI/refactor churn.
    - Keep `CHANGELOG.md` free of bead IDs and private identifiers.
  - **Where notes land:**
    - CLI releases add `## X.Y.Z` at the top of `CHANGELOG.md` (right below the header
      and link to `docs/dev-publishing.md#release-notes`, with no `## Unreleased` bullet
      queue).
    - macOS releases add `apps/macos/release-notes/<VERSION>.md`, as today.
  - **Release validation (`devtools/release_plan.py` and `devtools/release_check.py`):**
    - Replace `_check_changelog_queue_empty()` in
      `devtools/release_plan.py validate-tag` with
      `_check_changelog_has_version(root, expected_version)`, verifying that
      `CHANGELOG.md` contains a non-empty `## <X.Y.Z>` section for the exact version
      being tagged.
    - In `devtools/release_check.py`, replace the empty-queue check with: for `python`,
      confirm `CHANGELOG.md` has a section for the candidate version (or warn if not yet
      drafted on a pre-prep SHA); for `macos`, confirm
      `apps/macos/release-notes/<VERSION>.md` exists and is non-empty (which
      `apps/macos/scripts/ci-release-check.sh` already enforces).

#### 2. Tag-Based macOS App-Contract Version Check (`devtools/check_app_contract.py`)

- Delete fragment-coupled functions and constants: `change_problems()`,
  `_branch_marks()`, `release_problems()`, `CHANGE_MARK`, `FIX_MARK`, `--against`, and
  the private `devtools.changelog._git` import (replace with a local 10-line `_git()`
  helper).
- Keep all real contract checks in `check()`: `source_problems()`, `golden_problems()`,
  `copies_problems()`, and `workflow_problems()`.
- Add `previous_release_tag(root, target_version)` and
  `version_problems(root, target_version, since=None)` plus CLI subcommand
  `python -m devtools.check_app_contract check-release --version X.Y.Z [--since TAG]`:
  - Finds the newest `v*` semver tag strictly below `target_version` (unless `--since`
    is explicit).
  - If `target_version` is a patch release (`Z > 0`):
    - Compares `declared_surface()` at `HEAD` against `declared_surface()` at `prev_tag`
      (covering `apps/macos/metab-contract.toml` and
      `tests/golden/app-contract-copies.txt`). If they differ, **fail closed**: a
      declared contract surface or copied constant changed and must ship as `X.(Y+1).0`
      or a major release.
    - If `declared_surface()` matches but `tests/golden/app-contract.txt` changed since
      `prev_tag`, require explicit `--allow-contract-fix` confirmation in pre-tag
      `check-release` and `release_check.py --version X.Y.Z`, while emitting a GitHub
      Actions `::warning::` annotation in `validate-tag` on immutable tag pushes.
  - Wire `version_problems()` directly into `devtools/release_plan.py validate-tag` (so
    it is impossible to tag a patch release that altered the app contract) and into
    `devtools/release_check.py --product macos|python`.

#### 3. Single-Sourced Lint Runner and Deduplicated Doc-Footer Check

- In `devtools/lint.py`, expose `--repo-checks` for both fix mode and `--check` mode (or
  run the shared repo-checks runner after auto-fixes in `make lint`), removing the
  duplicated 12-line serial command list from `Makefile`’s `lint:` target so `make lint`
  and `make lint-check` run the exact same invariant set.
- Keep `devtools/public_hygiene.py` focused strictly on **public-hygiene risks** (banned
  tokens, private paths, private issue prefixes, dangling legacy doc names, stale
  implementation markers, double-encoded UTF-8), and move or consolidate the
  `common-doc-guidelines.md` footer check into one single-sourced test in
  `tests/test_docs_discipline.py` over `_durable_footer_docs(repo)` (executed inside
  `devtools/lint.py::_repo_check_commands()` so `docs-only` CI runs enforce it too),
  deleting `find_documentation_findings()`, its duplicate exemption sets in
  `public_hygiene.py`, and the redundant architecture-only footer test.

#### 4. Slim Project Indexing and Spec Hygiene

- Retire `TODO.md` and replace its handful of links (`docs/README.md`,
  `docs/metabrowser-architecture.md`, `docs/project/README.md`, `docs/dev-workflow.md`,
  `tests/test_docs_discipline.py`, `devtools/ci_gate.py`, `tests/test_pre_push.py`) with
  direct references to `docs/project/README.md`, `CHANGELOG.md`, and `tbd`.
- Slim `docs/project/README.md` to own the **durable** architecture and format index
  (`Architecture`, `Interface Implementation`, `Built-In Plugin Architecture`,
  `Formats`, and current QA checklists), plus concise pointers to the record directories
  (`specs/active/`, `specs/done/`, `specs/paused/`, `specs/archive/`, `research/`,
  `reviews/`, `qa/`) instead of 450 lines of hand-maintained paragraph summaries for
  dated records.
- Narrow `test_project_index_reaches_every_record` in `tests/test_docs_discipline.py` to
  `test_project_index_reaches_every_architecture_and_format_doc` (covering
  `docs/project/architecture/`), while keeping `test_relative_links_resolve` across all
  authored Markdown so broken links in specs and records still fail CI.
- Move already-superseded and shipped active specs out of `docs/project/specs/active/`:
  `plan-2026-11-16-fast-ci.md` to `specs/archive/`,
  `plan-2026-12-01-readme-demo-video-release-artifact.md` to `specs/done/`, and any
  other completed specs confirmed during execution.

#### 5. Unfork Stale `tbd` Shortcuts (`mb-dbue`) and Rationalize the Startup-Script Gate (`mb-p6wg`)

- Compare all 8 forked files in `docs/tbd/shortcuts/` against installed `tbd` 0.11.0
  using `tbd docs diff <name>`:
  - Unfork every shortcut whose PR-sizing / review-unit guidance is already adequately
    covered upstream (`tbd docs unfork <name>`).
  - If any concise Metabrowser-specific PR-sizing sentence is still missing upstream and
    worth keeping, place a 3-line note in `docs/dev-workflow.md#pull-requests` rather
    than maintaining 8 stale forked shortcut copies, and remove the now-empty
    `docs/tbd/` and `.tbd/doc-forks/` exemption clutter.
    Close `mb-dbue`.
- In `devtools/check_startup_scripts.py` and
  `explorations/performance-loop/performance-budgets.toml`:
  - **Keep** the hard gate on `tests/dom/shell-startup-requests.js` (no on-demand bundle
    or dynamic import may leak into the eager pre-`DOMContentLoaded` startup path) and
    `startup_script_requests` (catches accidental extra `<script>` tags).
  - **Demote** `startup_script_transfer_kb` (`220 KB`) from a hard lint-blocking gate
    (`policy = "gate"`) to an informational reported trend (`policy = "target"` in
    `performance-budgets.toml`, printed by `check_startup_scripts.py` without failing
    `make lint-check` over a few bytes of comments), and replace the 110-line historical
    byte-shaving log in `performance-budgets.toml` with a brief note pointing to
    `exp-084` and `first_row_ms`. Close `mb-p6wg` (and fold `mb-u1df`’s remaining
    `branch_on_origin` SDK cleanup or note it separately).

#### 6. Clean Up Stale CLI and Architecture Map Drift

- Update stale flat-CLI flag references in `AGENTS.md` (`--api` → `metab api`) and
  `docs/project/architecture/arch-views-models-routes.md` (`--show`, `--api`, `--ref`,
  `--event-log`), and remove the duplicate `sqlite` table row in
  `arch-views-models-routes.md`.
- Remove the hand-maintained prose paragraph of all registered plugin hooks in
  `arch-views-models-routes.md` (and its three mirror assertions in
  `tests/test_views_models_routes.py`), pointing directly to
  [the parity registry](../../architecture/arch-parity-registry.md) where
  `devtools/check_parity.py` already enforces exact route-by-route registration and
  golden coverage. Keep `tests/test_views_models_routes.py` checking kinds, default
  views, containers, and top-level address spaces.

## Implementation Plan

Two phases, one reviewable pull request per phase.

### Phase 1: Retire `changelog.d/` and Upgrade App-Contract Versioning to Tag Comparison

PR boundary: one standalone pull request covering `mb-rxm8`, `mb-0vkr`, and `mb-ovf7`.

- [x] (`mb-rxm8`) Delete `changelog.d/` (including the queued fragments and
  `README.md`), `apps/macos/changelog.d/` (queued fragments and `README.md`),
  `devtools/changelog.py`, and `tests/test_changelog.py`.
- [x] (`mb-rxm8`) Remove fragment-queue plumbing from `Makefile`, `devtools/lint.py`,
  `devtools/pre_push.py`, `devtools/ci_gate.py`, `devtools/public_hygiene.py`,
  `tests/test_docs_discipline.py`, `tests/test_ci_gate.py`,
  `tests/test_public_hygiene.py`, and `apps/macos/scripts/ci-release-check.sh`.
- [x] (`mb-0vkr`) Refactor `devtools/check_app_contract.py`, `devtools/app_contract.py`,
  and `tests/test_check_app_contract.py`: remove fragment-marker checks
  (`change_problems`, `_branch_marks`, `release_problems`, `--against`), move stdlib tag
  comparison helpers into `devtools/app_contract.py`, and add `check-release` /
  `version_problems()` comparing `declared_surface()` and `app-contract.txt` directly
  against the previous `v*` tag.
- [x] (`mb-0vkr`) Update `devtools/release_plan.py`, `devtools/release_check.py`,
  `tests/test_release_plan.py`, `tests/test_release_check.py`, and
  `.github/workflows/publish.yml` to replace empty-queue checks with `CHANGELOG.md`
  release-section validation and `app_contract.version_problems()`.
- [x] (`mb-ovf7`) Update `CHANGELOG.md` header and release-notes documentation in
  `docs/dev-publishing.md`, `apps/macos/README.md`, `AGENTS.md`, `CONTRIBUTING.md`,
  `docs/dev-workflow.md`, `docs/guide-installation.md`, `docs/agent-workflows.md`,
  `docs/plugin-sdk-reference.md`, `docs/plugin-adding-a-language.md`,
  `skills/metabrowser/SKILL.md`, and `docs/project/architecture/arch-app-contract.md` to
  document judgment-based release-time synthesis.
- [x] Run `make format` and `make verify`.

### Phase 2: Clean Up Adjacent Repository Ceremony

PR boundary: one standalone pull request covering `mb-hiuu`, `mb-i0rj`, `mb-dbue`, and
`mb-p6wg` (`mb-u1df` stays open for its remaining `branch_on_origin` SDK cleanup).

- [x] (`mb-hiuu`) Single-source `make lint` and `make lint-check` repo checks inside
  `devtools/lint.py` so `Makefile` has one check list and both targets run identical
  checks.
- [x] (`mb-hiuu`) Consolidate the `common-doc-guidelines.md` footer check into one test
  in `tests/test_docs_discipline.py` and remove `find_documentation_findings()` from
  `devtools/public_hygiene.py` (updating `tests/test_public_hygiene.py`).
- [x] (`mb-i0rj`) Retire `TODO.md`, slim `docs/project/README.md` to durable
  architecture, format, and QA-checklist docs plus directory pointers, narrow the
  project-index reachability test in `tests/test_docs_discipline.py` to
  architecture/format docs, and move superseded/shipped specs
  (`plan-2026-11-16-fast-ci.md`,
  `plan-2026-12-01-readme-demo-video-release-artifact.md`) out of `specs/active/`.
- [x] (`mb-dbue`) Unfork redundant shortcuts in `docs/tbd/shortcuts/` via
  `tbd docs unfork`, keeping any genuinely needed Metabrowser-specific PR-sizing
  sentence in `docs/dev-workflow.md#pull-requests`.
- [x] (`mb-p6wg`) Demote `startup_script_transfer_kb` (`220 KB`) to an informational
  trend in `devtools/check_startup_scripts.py` and `performance-budgets.toml` while
  preserving the eager-tier isolation and script-count gates.
- [x] (`mb-i0rj`) Fix stale flat-CLI flag references in `AGENTS.md` and
  `docs/project/architecture/arch-views-models-routes.md`, remove the duplicate `sqlite`
  row, and point plugin-hook enumeration to `arch-parity-registry.md` (simplifying
  `tests/test_views_models_routes.py`).
- [x] Run `make format` and `make verify`.

## Testing Strategy

- **Unit tests for new tag-based app-contract check
  (`tests/test_check_app_contract.py`):**
  - Patch release (`0.18.1`) with an unchanged `declared_surface()` and unchanged golden
    passes.
  - Patch release (`0.18.1`) with an added/changed flag, route, JSON key, or copied
    constant since `v0.18.0` fails closed with an actionable minor-bump message.
  - Minor release (`0.19.0`) with a changed `declared_surface()` passes.
  - Patch release (`0.18.1`) where only `app-contract.txt` changed warns / requires
    explicit contract-fix confirmation.
- **Release tooling tests (`tests/test_release_plan.py`, `tests/test_release_check.py`,
  `apps/macos/scripts/test-release-logic.sh`):**
  - `validate-tag` rejects a tag whose version has no `## X.Y.Z` section (or an empty
    section) in `CHANGELOG.md`, and rejects a patch tag whose app contract changed since
    the previous `v*` tag.
  - `release_check.py` passes with no `changelog.d/` or `apps/macos/changelog.d/`
    directories present.
  - `ci-release-check.sh` passes without `apps/macos/changelog.d/`.
- **Lint, pre-push, docs, and startup-script tests:**
  - `tests/test_pre_push.py`, `tests/test_ci_gate.py`, `tests/test_docs_discipline.py`,
    `tests/test_public_hygiene.py`, `tests/test_check_startup_scripts.py`, and
    `tests/test_views_models_routes.py`.
- **Full repository gate:** `make verify` green on each phase’s pull request, plus CI
  `ci-ok` green on `main`.

## Rollout Plan

- **Preserving context from currently queued fragments (40 CLI and 4 macOS files on
  `origin/main`):** Deleting `changelog.d/` and `apps/macos/changelog.d/` in Phase 1
  loses no information: every change since `v0.18.0` and `macos-v0.1.0` lives in
  `git log v0.18.0..HEAD` (and `macos-v0.1.0..HEAD`), in its merged pull requests, and
  in its `tbd` beads—and the deletion commit itself preserves the old fragment text in
  Git history if a release author ever wants to cross-check it when drafting `v0.19.0`
  or `macos-v0.2.0`.
- **First release under the new workflow:** When cutting `v0.19.0` (CLI) and
  `macos-v0.2.0` (native app), draft the notes directly from
  `git log --first-parent v0.18.0..HEAD` / `macos-v0.1.0..HEAD` plus diffs and
  referenced beads, and verify `make release-check` and `release-rehearsal.yml` pass
  with the new `CHANGELOG.md` section and tag-based contract checks.

## Open Questions

All three open questions were settled on 2026-12-26:

1. **Footer enforcement (`common-doc-guidelines.md`):** Settled as recommended — keep a
   single check in `tests/test_docs_discipline.py` over durable guides and architecture
   docs, and remove `find_documentation_findings()` from `devtools/public_hygiene.py`.
2. **Deleting `TODO.md` vs.
   keeping a minimal pointer:** Settled as recommended — delete `TODO.md` outright in
   Phase 2.
3. **Startup-script byte budget (`mb-p6wg`):** Settled as recommended — keep
   `shell-startup-requests.js` eager-tier isolation and `startup_script_requests` as
   hard gates while demoting `startup_script_transfer_kb` (`220 KB`) to an informational
   trend.

## References

- [Publishing](../../../dev-publishing.md)
- [Development](../../../dev-workflow.md)
- [The macOS App’s Contract with metab](../../architecture/arch-app-contract.md)
- [Views, Models, and Routes](../../architecture/arch-views-models-routes.md)
- [Parity Registry](../../architecture/arch-parity-registry.md)
- [Fast Two-Minute CI and Release Engineering Overhaul](plan-2026-12-23-fast-ci-and-release-engineering.md)
- Related beads: `mb-a4fa` (original `changelog.d/` introduction), `mb-dbue` (stale
  local `tbd` shortcut forks), `mb-p6wg` and `mb-u1df` (startup-script byte gate).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
