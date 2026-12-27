# Plan: Fast Two-Minute CI and Release Engineering Overhaul

**Date:** 2026-12-23 (last updated 2026-12-27)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Done. Phases 0–4 merged to `main` in pull requests #1151 (`36d76e874`,
`mb-ez3h`), #1157 (`2d90cea7d`, `mb-9vx6`), #1165 (`5ad6ff9f9`, `mb-5ou4`), #1166
(`af767fe4b`, `mb-v7xe`), and #1167 (`9a456ea95`, `mb-xs2n`), with all five
architectural decisions (D1 through D5) confirmed on 2026-12-23 and both credential-free
live rehearsals verified green on 2026-12-24 (`release-rehearsal.yml` run `51468731416`,
`macos-release-rehearsal.yml` run `51468739044`). Supersedes the workflow topology and
open Phase 3 questions of [Plan for Fast CI](../archive/plan-2026-11-16-fast-ci.md)
under epic `mb-3mqe`. Owner-only repository settings and residual CI maintenance
follow-ups remain tracked under `mb-3mqe` (`mb-m4ct` for the `main` `ci-ok` ruleset) and
`O4` (Apple Developer signing secrets).

## Overview

Between November 16 and December 23, 2026, Metabrowser’s test suite nearly doubled: from
6,507 tests across 387 modules, 20 Chrome modules, and 80 tryscript goldens to 12,230
tests across 618 modules, 72 Chrome modules, 180 tryscript goldens, and 75 `.txt`
goldens (at commit `3ac58a021`). Because the workflow topology, sharding, and test
harnesses did not evolve with that growth, routine development cycles slowed to 15 to 25
minutes or more:

- Every push to `main`—even a documentation-only merge such as pull request #1148 (run
  `51365865210`)—launches 51 active jobs consuming 219.9 runner minutes, exceeding the
  account’s concurrent-runner ceiling and self-queueing Chrome jobs by up to 6.2 minutes
  (median 10.1 minutes, p90 11.8 minutes, reruns up to 47.6 minutes).
- Every agent merge serializes behind that `main` run under the `AGENTS.md` merge
  protocol, and multiple concurrent pull requests collide on the same runner pool
  (observed spans of 14.7 to 18.0 minutes on open stacked PRs #1062 through #1091).
- Documentation-only pull requests (#1150, #1148, #1143, #1021) still run 15 to 16 jobs
  for 5.2 to 9.3 minutes and 30 to 34 runner minutes, despite pull request #1123 already
  adding a path-aware local pre-push classifier (`devtools/pre_push.py`).
- Every pytest job spends 24 to 37 seconds importing all 12,230 tests before filtering,
  each Chrome shard pays a 30.1-second cold warm-up plus ~19 separate Chrome launches,
  committed shard weights (`devtools/shard_weights.json`, from run `45976882655`) are 26
  days stale (leaving 39 unit files, 13 Chrome modules, and 21 goldens unweighted and
  creating 2 to 3 minutes of shard skew), and monolithic/sleep-bound tests cap shard
  floors (`test_github_pulls.py` at 153.5 s, `test_checkout_overlay.py` at 98.0 s,
  `test_files_totals_stable_chrome.py` at 92.4 s, `test_chip_affordance_chrome.py` at
  104.7 s).
- The nightly soak workflow (`nightly.yml`) failed 9 of the last 10 days because
  `devtools/ci_report.py` aborts without retry or graceful degradation when GitHub’s API
  returns HTTP 502 on historical rerun attempts (`50565383749/attempts/2`,
  `47719571599/attempts/2`).
- The PyPI publish workflow (`publish.yml`) takes 42 to 44 minutes (`v0.18.0`, run
  `50499556212`) running `make verify` serially inside a single privileged job holding
  `environment: pypi` and `id-token: write`, lacks `timeout-minutes` and `concurrency`,
  runs after the public GitHub Release is already published, and has no credential-free
  rehearsal path. Meanwhile, `macos-release.yml` never executes `make macos-test` on the
  tagged commit, and `macos-app.yml` cancels `push` runs on `main`.

This plan applies `tbd guidelines` (`ci-and-gates-rules`, `release-engineering-rules`,
`general-testing-rules`, and `supply-chain-hardening`) to bring routine pull request CI
to roughly 2 minutes (under 75 seconds for documentation-only changes), keep `main`
pushes near 3 minutes without self-queueing, reduce workflow and script complexity, move
deep compatibility matrices to scheduled and release gates, and harden both Python and
macOS release pipelines with safe credential-free rehearsals.

## Goals

- **Fast routine pull requests:** Documentation-only PRs finish in ~45 to 75 seconds;
  non-browser code PRs finish in ~1.8 to 2.2 minutes; browser code PRs finish in ~2.2 to
  2.8 minutes.
- **Fast, non-blocking `main` pushes:** Documentation merges finish in ~1.5 minutes;
  code merges finish in ~3.0 to 3.5 minutes across ~24 jobs (~55 to 70 runner minutes),
  staying below the concurrent-runner ceiling so `main` never self-queues or starves
  PRs.
- **Same or broader total coverage:** Every check currently run remains covered across
  the four-tier cadence, and `make test-macos` (on `macos-26`) plus
  `make test-live-github` graduate from manual-only steps into automated Nightly and
  pre-release gates.
- **Lower complexity and single-sourced Python gates:** Replace 505 lines of Bash
  (`devtools/ci_plan.sh` and `devtools/ci_verdict.sh`), 11 copies of uv/Node setup YAML,
  the 8-job hardcoded `stack-integration` matrix, and the `main`-red API-polling /
  `tested=yes` log-scraping dance with one strict-typed, unit-tested Python planner
  (`devtools/ci_gate.py`) shared with `devtools/pre_push.py` and one local composite
  action (`.github/actions/setup-env`).
- **Hardened, fast, rehearsable release engineering:** Isolate PyPI publication
  authority (`id-token: write`, zero `contents: write`) into a ~15-second job fed by a
  read-only, cache-free, parallel ~6 to 8 minute reusable gate (`_release-gate.yml`)
  that builds artifacts once, validates them, emits an immutable artifact manifest and
  checksums, supports credential-free rehearsal (`release-rehearsal.yml`), and triggers
  on `v*` tags before the public GitHub Release is created.
  Add `make macos-test` gating and rehearsal parity to macOS releases, and document the
  complete pre-release checklist and `devtools/release_check.py` readiness command.

## Non-Goals

- Weakening, deleting, or quarantining behavioral assertions to buy speed.
- Automatically retrying failing product tests to mask flakes.
- Switching to paid larger GitHub runners or self-hosted runner infrastructure.
- Enabling Apple Developer ID signing secrets in `macos-release` (owner setup O4 remains
  separate; the workflow keeps explicit `MACOS_RELEASE_SIGNING_MODE` switching).

## Background

### Confirmed Architectural Decisions (2026-12-23)

1. **D1 — Trunk (`main`) push matrix versus Nightly and Release matrix:** On `push` to
   `main`, run `unit`, `goldens`, and `serial` on all four supported Python interpreters
   (`3.12`, `3.13`, `3.14`, `3.14t`), run `chrome` on `3.13` only, and run
   `admitted-git` on `2.43.7` and `2.50.1` (the `ubuntu-26.04` runner already ships Git
   `2.56.1`, which `unit` exercises).
   Run 4-Python `chrome`, all three `admitted-git` releases (`2.43.7`, `2.50.1`,
   `2.56.1`), `make test-macos` on `macos-26`, and `make test-live-github` in
   `nightly.yml` and `_release-gate.yml`.
2. **D2 — Retire `main`-red PR inflation and manual `tested=yes` log scraping:** Remove
   `plan`’s GitHub Actions API polling, dynamic PR matrix inflation on red `main`, and
   `AGENTS.md`’s manual `main-red run=<id> head=<sha> tested=yes` log-reading rules.
   Rely on a fast ~3-minute `main` push gate, a GitHub ruleset requiring `ci-ok` (owner
   bead `mb-m4ct`), and the simple rule to fix or revert a red `main` directly.
3. **D3 — Deprecate `stack-integration` for informal `--base` chains:** Retire the
   hardcoded 8-job `stack-integration` matrix.
   Formal GitHub stacks (`gh stack`, required by `AGENTS.md`) already include `main` in
   GitHub’s merge ref; keep a fast `git merge-tree` conflict check in `plan` so a branch
   conflicting with `main` fails immediately without duplicating the entire test suite.
4. **D4 (Option A2) — Tag-triggered `publish.yml` with zero `contents: write`:** Trigger
   `publish.yml` on `push: tags: ["v*"]` (matching `macos-release.yml`). Run `plan` →
   `_release-gate.yml` (read-only, `cache-mode: none`, parallelized ~6 to 8 minutes) →
   `publish-pypi` (`environment: pypi`, `id-token: write`, `contents: read`, ~15
   seconds) → `verify-pypi` (read-only PyPI clean-install probes and separate
   release-evidence record).
   Create the public GitHub Release via `gh release create vX.Y.Z --verify-tag` only
   after `publish.yml` succeeds on PyPI. Provide `release-rehearsal.yml`
   (`workflow_dispatch` with explicit immutable `commit_sha`) calling the exact same
   `_release-gate.yml` with zero publish credentials.
5. **D5 — Shared warm headless Chrome per shard:** Reuse one warm headless Chrome
   process per pytest process/shard and isolate each standard Chrome test in a fresh
   incognito CDP browser context (`Target.createBrowserContext`). Tests that require
   custom Chrome CLI flags, custom profile preferences (`minimumFontSize`), or test
   process-group/startup lifecycle directly continue launching isolated Chrome
   processes.

## Design

### Approach: Four-Tier Verification and Release Cadence

| Tier | Trigger | Target Wall Clock | Coverage Scope |
| --- | --- | --- | --- |
| **Tier 0: Local** | `pre-commit` and `pre-push` | 5 s commit, 30 to 90 s push | `devtools/pre_push.py` sharing path rules with `devtools/ci_gate.py`. |
| **Tier 1: PR Gate** | `ci.yml` on `pull_request` | 45 to 75 s docs; 1.8 to 2.2 min code; 2.2 to 2.8 min browser | Path-aware classes (`docs-only`, `macos-only`, `code-non-browser`, `code-browser`) on Python `3.13`; pre-collection file sharding; shared warm Chrome; conditional `admitted-git` (`2.43.7`); dedicated `serial` job; fast `merge-tree` conflict check. |
| **Tier 2: Trunk Gate** | `ci.yml` on `push` to `main` | ~1.5 min docs; ~3.0 to 3.5 min code | Docs fast-path for pure doc merges; full code merges run 4-Python `unit`/`goldens`/`serial`, `3.13` `chrome`, `2.43.7` + `2.50.1` `admitted-git`, `lint`, `distribution`, `demo` (~24 jobs, ~55 to 70 runner-min). |
| **Tier 3: Nightly Deep Matrix and Soak** | `nightly.yml` (daily + `workflow_dispatch`) | ~10 to 15 min off-peak | 4-Python `chrome`, all three `admitted-git` builds, `make test-macos` (`macos-26`), read-only `make test-live-github`, 3x serial and Chrome soak, resilient `ci-report --check` with shard-skew check, and automated GitHub Issue alert on failure. |
| **Tier 4: Release Gate and Publishing** | `release-rehearsal.yml`, `publish.yml` (`v*`), `macos-release-rehearsal.yml`, `macos-release.yml` (`macos-v*`) | ~6 to 8 min Python; ~10 to 15 min macOS | Shared read-only, cache-free `_release-gate.yml` running full Tier 3 matrix + build-once artifact manifest; isolated ~15 s `publish-pypi` (`id-token: write`); PyPI clean-install verification; macOS `make macos-test` gate; `devtools/release_check.py` readiness check. |

### Components

- **Observability and weights (`devtools/ci_report.py`,
  `devtools/shard_weights.json`):** Retry transient GitHub 5xx responses and skip
  unreadable historical rerun attempts with explicit warnings rather than crashing
  `nightly.yml`’s `time-limits` job.
  Add shard-skew and unweighted-module reporting.
  Refresh `devtools/shard_weights.json` from a current green `main` run.
- **Pre-collection file sharding (`devtools/shard_files.py`, `tests/suite_tiers.py`,
  `tests/test_suite_gates.py`, `Makefile`):** Enumerate test files deterministically by
  tier before pytest starts, handing each shard only its own modules so collection drops
  from 24 to 37 seconds to ~1 to 9 seconds.
  Keep a structural gate test verifying that every `tests/test_*.py` module belongs to
  the union of pre-collection tier file sets and no module can be silently omitted.
  Decouple the `serial` tier into its own tiny job.
- **Shared warm Chrome harness (`tests/dom/chrome-session.mjs`,
  `tests/chrome_starts.py`, `tests/conftest.py`):** Maintain one warm headless Chrome
  browser per pytest worker when `METABROWSER_SHARED_CHROME_WS` is set, creating and
  disposing a fresh incognito CDP `BrowserContext` per test while leaving custom-profile
  and process-lifecycle tests on isolated browser instances.
- **Monolithic and sleep-bound test refactoring:** Split `tests/test_github_pulls.py`,
  `tests/test_checkout_overlay.py`, and `tests/test_github_checkout.py` into focused
  modules; replace fixed 1.5 to 2.0 second sleeps and 20,000-file disk churn in
  `tests/test_files_totals_stable_chrome.py` with synchronized deterministic holds;
  consolidate server/theme setup in `tests/test_chip_affordance_chrome.py`; split the
  slowest >55-second tryscript goldens; deduplicate
  `tests/test_check_parity.py::test_the_real_table_passes` (covered in `lint`); and
  narrow `admitted-git` to floor-dependent modules/tests.
- **Unified Python CI gate (`devtools/ci_gate.py`, `devtools/pre_push.py`):** Single
  strict-typed Python module owning path classification (`docs-only`, `wheel-docs`,
  `macos-only`, `git-acquisition`, `browser`, `full`), shard plans, `merge-tree`
  conflict checking, and `ci-ok` verdict logic.
  Shared by local `pre_push.py` (deleting its Bash regex scraper) and CI workflows
  (deleting `devtools/ci_plan.sh` and `devtools/ci_verdict.sh`). Explicitly inspects
  `pyproject.toml`’s `force-include` wheel docs so changes to packaged CLI help docs
  still run `distribution`.
- **Composite setup action (`.github/actions/setup-env/action.yml`):** Replaces all 11
  copies of uv/Node setup across workflows, enforces PR read-only cache restore with
  `push`-to-`main`-only cache save, and supports explicit `cache-mode: none` for release
  artifact producers.
- **Workflows and checkers
  (`.github/workflows/{ci,nightly,macos-app,_release-gate,release-rehearsal,publish,macos-release,macos-release-rehearsal}.yml`,
  `devtools/check_ci.py`, `devtools/check_supply_chain.py`, `devtools/release_plan.py`,
  `devtools/release_check.py`):** Enforce fixed concurrency namespaces, PR-only
  cancellation on validation workflows, non-cancelling per-tag concurrency on release
  workflows, `timeout-minutes` on every runner job (including reusable callees),
  composite-action inspection, least-privilege permissions, and cache-free release
  builds.

### API Changes

None. No product routes, CLI user surfaces, plugin SDK contracts, or persisted user
formats change.

## Implementation Plan

### Phase 0: Observability, Fresh Shard Weights, and Immediate Compliance Fixes

- [x] Commit this plan spec, register it in `docs/project/README.md`, and cross-link
  from `docs/project/specs/archive/plan-2026-11-16-fast-ci.md`.
- [x] Harden `devtools/ci_report.py` with retry on transient 5xx errors and explicit
  warning/skip on permanently unreadable historical attempts (with positive and negative
  tests in `tests/test_ci_report.py`).
- [x] Refresh `devtools/shard_weights.json` from the newest green `main` run so all
  current unit, Chrome, and golden files are balanced.
- [x] Fix `macos-app.yml` concurrency
  (`cancel-in-progress: ${{ github.event_name == 'pull_request' }}`, fixed group
  namespace, measured `timeout-minutes: 20`) and deduplicate
  `tests/test_check_parity.py::test_the_real_table_passes` (retaining all parity checker
  negative tests and adding a test pinning `devtools/lint.py`’s parity invocation).
- [x] Lighten feature-branch `devtools/pre_push.py` to run `make lint-check` plus any
  directly changed unit test modules and tryscript goldens (keeping full local
  `make lint-check test` for direct pushes to `main`, release tags, and fail-closed
  cases), so concurrent local agents do not each spend 20 to 44 minutes repeating the
  full test suite before CI.

### Phase 1: Pre-Collection Sharding, Shared Warm Chrome, and Outlier Tests

- [x] Add `devtools/shard_files.py` and wire `Makefile` + `tests/suite_tiers.py` +
  `tests/test_suite_tiers.py` + `tests/test_shard_files.py` so `test-parallel`,
  `test-chrome`, `test-serial`, and `test-admitted-git` pass only their own tier/shard
  files to pytest while proving complete partition coverage.
- [x] Implement shared warm headless Chrome per pytest shard (D5) in
  `tests/dom/chrome-session.mjs`, `tests/dom/chrome-shared-daemon.mjs`,
  `tests/chrome_starts.py`, and `tests/conftest.py` using CDP
  `Target.createBrowserContext`, keeping custom-profile and lifecycle tests on isolated
  browser launches.
- [x] Split `tests/test_github_pulls.py` (6 modules), `tests/test_checkout_overlay.py`
  (3 modules), and `tests/test_github_checkout.py` (2 modules) into balanced modules;
  optimize `tests/test_files_totals_stable_chrome.py` and
  `tests/test_chip_affordance_chrome.py` without dropping any assertion.
  (Refresh `devtools/shard_weights.json` from the post-merge `main` run so the new split
  modules and shared-Chrome timings are weighed.)

### Phase 2: Unified Python CI Gate, Composite Action, and Fast Tier 1/2 `ci.yml`

- [x] Create `.github/actions/setup-env/action.yml` with PR read-only cache restore,
  `main`-only cache save, and `cache-mode: none` support for release jobs.
- [x] Build `devtools/ci_gate.py` (with full unit test suite `tests/test_ci_gate.py`)
  and refactor `devtools/pre_push.py` to import its shared classifier (including
  `pyproject.toml` wheel-doc awareness); delete `devtools/ci_plan.sh` and
  `devtools/ci_verdict.sh`.
- [x] Restructure `.github/workflows/ci.yml` per D1, D2, and D3 (path-aware PR classes,
  dedicated `serial` job, conditional `admitted-git`, balanced shards, fast ~24-job
  `main` push path, `merge-tree` conflict check without `stack-integration`, fixed
  concurrency namespace, shallow checkouts where full history is unnecessary).
- [x] Update `devtools/check_ci.py`, `tests/test_check_ci.py`, `AGENTS.md`,
  `docs/dev-e2e-testing.md`, and `docs/dev-workflow.md` to enforce and document the new
  contracts.

### Phase 3: Deep Nightly Matrix, macOS Tier in CI, and Failure Ownership

- [x] Upgrade `.github/workflows/nightly.yml` to run 4-Python Chrome, all three
  `admitted-git` builds, `make test-macos` on `macos-26`, read-only
  `make test-live-github`, 3x serial and Chrome soak, and resilient `ci-report --check`
  with shard-skew and unweighted-file checks.
- [x] Add automated failure alerting (opening or commenting on a tracked Nightly failure
  issue) and verify via `workflow_dispatch`.

### Phase 4: Release Engineering Overhaul, Rehearsal Workflows, and Live Safe Test

- [x] Build `devtools/release_plan.py` and `devtools/release_check.py` (tested Python
  programs for immutable identity checks, `[tool.uv.sources]` / changelog / doc-pin
  checks, immutable `artifact-manifest.json` generation and digest verification,
  idempotent PyPI state classification, separate `release-evidence.json` emission, and
  pre-release readiness verification).
- [x] Create `.github/workflows/_release-gate.yml` (`contents: read`,
  `cache-mode: none`, parallel full Tier 3 matrix + build-once artifact manifest) and
  credential-free `.github/workflows/release-rehearsal.yml` (`workflow_dispatch` on
  explicit commit SHA).
- [x] Refactor `.github/workflows/publish.yml` per D4 Option A2 (`push: tags: ["v*"]`,
  per-tag `concurrency`, `plan` → `_release-gate` → isolated `publish-pypi` with
  `id-token: write` and zero `contents: write` → `verify-pypi`).
- [x] Harden `.github/workflows/macos-release.yml` (add `make macos-test` +
  `test_present.py` job on `macos-26` before `sign`, explicit `cache-mode: none` and
  measured timeouts) and add `.github/workflows/macos-release-rehearsal.yml`.
- [x] Update `devtools/check_ci.py`, `devtools/check_supply_chain.py`,
  `SUPPLY-CHAIN-SECURITY.md`, and `docs/dev-publishing.md` (clear end-to-end release
  procedure, pre-release checklist, rehearsal steps, and recovery paths).
- [x] Execute a safe live rehearsal of both `release-rehearsal.yml` and
  `macos-release-rehearsal.yml` via `gh workflow run` against `main`’s commit SHA and
  verify end-to-end green completion (verified green on 2026-12-24 against `9a456ea95`:
  `release-rehearsal.yml` run `51468731416`, `macos-release-rehearsal.yml` run
  `51468739044`).

## Testing Strategy

- **Unit and negative-probe coverage:** Every gate script (`ci_gate.py`, `ci_report.py`,
  `shard_files.py`, `release_plan.py`, `release_check.py`, `check_ci.py`,
  `check_supply_chain.py`) has positive and negative pytest coverage proving invalid
  configs, dropped tiers, missing timeouts, privilege escalations, bad digests, and
  empty selections fail loudly.
- **Partition completeness:** Structural tests prove the union of pre-collection shard
  file lists equals pytest’s full collection with zero omitted tests and zero
  duplicates.
- **Before/after CI measurements:** Run `make ci-report` after each phase lands to
  verify PR wall clock, `main` wall clock, runner minutes, and queue waits against
  targets.
- **Safe live release verification:** Trigger `release-rehearsal.yml` and
  `macos-release-rehearsal.yml` on `main`’s exact commit SHA after Phase 4 lands,
  confirming full parallel gate, build-once packaging, manifest integrity, and
  clean-venv smoke tests pass without touching PyPI or public GitHub Releases.

## Rollout Plan

1. Land Phase 0 first to restore Nightly observability and eliminate immediate shard
   skew.
2. Land Phase 1 to cut per-job collection, Chrome startup, and outlier test floors.
3. Land Phase 2 to switch PR and `main` CI to the fast, unified Python planner and
   composite action; owner enables the `main` branch ruleset requiring `ci-ok`
   (`mb-m4ct`).
4. Land Phases 3 and 4 to establish the Nightly deep matrix and hardened, rehearsable
   release workflows; run live credential-free rehearsals on `main` to verify end to
   end.

## Open Questions

- **Owner action (`mb-m4ct`):** Enabling the GitHub repository ruleset requiring GitHub
  Actions `ci-ok` on `main` requires repository admin rights.
- **Owner setup (`O4`):** Configuring Apple Developer signing secrets in the
  `macos-release` environment to flip `MACOS_RELEASE_SIGNING_MODE` from `unsigned-alpha`
  to `notarized` remains an owner step.

## References

- [Plan for Fast CI](../archive/plan-2026-11-16-fast-ci.md) (prior phases and historical
  baseline)
- [Why CI Takes Twenty Minutes](../../research/research-2026-11-16-ci-speed.md)
- [End-to-End Testing](../../../dev-e2e-testing.md)
- [Publishing](../../../dev-publishing.md)
- [Supply-Chain Security](../../../../SUPPLY-CHAIN-SECURITY.md)
- `tbd guidelines ci-and-gates-rules`, `release-engineering-rules`,
  `general-testing-rules`, `supply-chain-hardening`

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
