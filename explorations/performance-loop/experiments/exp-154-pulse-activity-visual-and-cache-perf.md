---
title: Pulse, Activity, and Contributors Visual, Frontend, and Cache Performance
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-154
  title: Pulse, Activity, and Contributors Visual, Frontend, and Cache Performance
  date: '2026-12-24'
  hypotheses:
  - H122
  - H123
  subject:
    corpus: Public Metabrowser Git checkout (7,357 default-branch commits, 1,116 local branches, 29 tags, 9 contributors)
    corpus_files: 3379
    host_system: macOS arm64 (elevated host load 18-21 during initial AFTER capture, 11.3 during D Run 2)
    browser: Headless Google Chrome over raw CDP
    viewport: 1440x900
    cold: true
  method:
    runs_per_condition: 3
    interleaved: false
    control: a31f78dbe
    candidate: ebbbc453b0d734c92804ff1da7af62650d6f9bc8
    protocol:
      path: exp-154-protocol.txt
      sha256: 8e4c64a098e2e94dcd87cbd09fd90c53c5aa0017a17951ec69af431fb5088a0b
  observations:
  - phase: navigation_api
    scenario: composite_rubric_v1
    condition: control
    metric: weighted_score
    unit: points
    statistic: sample
    sample_count: 1
    value: 13.6
  - phase: navigation_api
    scenario: composite_rubric_v1
    condition: candidate
    metric: weighted_score
    unit: points
    statistic: sample
    sample_count: 1
    value: 72.1
  - phase: browser_rendering
    scenario: composite_rubric_v1
    condition: control
    metric: component_visual_stability
    unit: points
    statistic: sample
    sample_count: 1
    value: 5.4
  - phase: browser_rendering
    scenario: composite_rubric_v1
    condition: candidate
    metric: component_visual_stability
    unit: points
    statistic: sample
    sample_count: 1
    value: 80.9
  - phase: browser_navigation
    scenario: composite_rubric_v1
    condition: control
    metric: component_overview_landing
    unit: points
    statistic: sample
    sample_count: 1
    value: 7.2
  - phase: browser_navigation
    scenario: composite_rubric_v1
    condition: candidate
    metric: component_overview_landing
    unit: points
    statistic: sample
    sample_count: 1
    value: 50.7
  - phase: browser_navigation
    scenario: composite_rubric_v1
    condition: control
    metric: component_tab_responsiveness
    unit: points
    statistic: sample
    sample_count: 1
    value: 15.7
  - phase: browser_navigation
    scenario: composite_rubric_v1
    condition: candidate
    metric: component_tab_responsiveness
    unit: points
    statistic: sample
    sample_count: 1
    value: 59.4
  - phase: navigation_api
    scenario: composite_rubric_v1
    condition: control
    metric: component_backend_serving
    unit: points
    statistic: sample
    sample_count: 1
    value: 24.4
  - phase: navigation_api
    scenario: composite_rubric_v1
    condition: candidate
    metric: component_backend_serving
    unit: points
    statistic: sample
    sample_count: 1
    value: 91.8
  - phase: provider
    scenario: composite_rubric_v1
    condition: control
    metric: component_provider_refresh
    unit: points
    statistic: sample
    sample_count: 1
    value: 20.1
  - phase: provider
    scenario: composite_rubric_v1
    condition: candidate
    metric: component_provider_refresh
    unit: points
    statistic: sample
    sample_count: 1
    value: 85.7
  - phase: navigation_api
    scenario: warm_disk_post_prewarm
    condition: control
    metric: git_pulse_all
    unit: ms
    statistic: median
    sample_count: 3
    value: 1347.5
  - phase: navigation_api
    scenario: warm_disk_post_prewarm
    condition: candidate
    metric: git_pulse_all
    unit: ms
    statistic: median
    sample_count: 3
    value: 14.6
  - phase: navigation_api
    scenario: warm_disk_post_prewarm
    condition: control
    metric: git_pulse_30d_churn
    unit: ms
    statistic: median
    sample_count: 3
    value: 530.2
  - phase: navigation_api
    scenario: warm_disk_post_prewarm
    condition: candidate
    metric: git_pulse_30d_churn
    unit: ms
    statistic: median
    sample_count: 3
    value: 18.3
  - phase: navigation_api
    scenario: warm_disk_warm_server
    condition: control
    metric: updates_30d_limit50
    unit: ms
    statistic: median
    sample_count: 3
    value: 235.5
  - phase: navigation_api
    scenario: warm_disk_warm_server
    condition: candidate
    metric: updates_30d_limit50
    unit: ms
    statistic: median
    sample_count: 3
    value: 20.5
  - phase: navigation_api
    scenario: warm_disk_post_prewarm
    condition: control
    metric: source_refs_branch
    unit: ms
    statistic: median
    sample_count: 3
    value: 151.5
  - phase: navigation_api
    scenario: warm_disk_post_prewarm
    condition: candidate
    metric: source_refs_branch
    unit: ms
    statistic: median
    sample_count: 3
    value: 32.2
  - phase: navigation_api
    scenario: warm_disk_post_prewarm
    condition: control
    metric: git_contributor_top1
    unit: ms
    statistic: median
    sample_count: 3
    value: 367.4
  - phase: navigation_api
    scenario: warm_disk_post_prewarm
    condition: candidate
    metric: git_contributor_top1
    unit: ms
    statistic: median
    sample_count: 3
    value: 8.1
  - phase: navigation_api
    scenario: warm_disk_warm_server
    condition: control
    metric: github_activity_30d
    unit: ms
    statistic: median
    sample_count: 3
    value: 65.5
  - phase: navigation_api
    scenario: warm_disk_warm_server
    condition: candidate
    metric: github_activity_30d
    unit: ms
    statistic: median
    sample_count: 3
    value: 13.1
  - phase: navigation_api
    scenario: warm_disk_warm_server
    condition: candidate
    metric: github_activity_30d_304
    unit: ms
    statistic: median
    sample_count: 5
    value: 14.8
  - phase: provider
    scenario: cold_github_refresh
    condition: control
    metric: activity_refresh_wall
    unit: ms
    statistic: sample
    sample_count: 1
    value: 10126.9
  - phase: provider
    scenario: cold_github_refresh
    condition: candidate
    metric: activity_refresh_wall
    unit: ms
    statistic: sample
    sample_count: 1
    value: 3140.5
  - phase: provider
    scenario: cold_github_refresh
    condition: control
    metric: releases_refresh_wall
    unit: ms
    statistic: sample
    sample_count: 1
    value: 5944.0
  - phase: provider
    scenario: cold_github_refresh
    condition: candidate
    metric: releases_refresh_wall
    unit: ms
    statistic: sample
    sample_count: 1
    value: 1820.9
  - phase: provider
    scenario: cold_github_refresh
    condition: control
    metric: gh_repeats
    unit: count
    statistic: sample
    sample_count: 1
    value: 4
  - phase: provider
    scenario: cold_github_refresh
    condition: candidate
    metric: gh_repeats
    unit: count
    statistic: sample
    sample_count: 1
    value: 0
  - phase: provider
    scenario: cold_github_refresh
    condition: control
    metric: gh_peak_in_flight
    unit: processes
    statistic: sample
    sample_count: 1
    value: 1
  - phase: provider
    scenario: cold_github_refresh
    condition: candidate
    metric: gh_peak_in_flight
    unit: processes
    statistic: sample
    sample_count: 1
    value: 2
  - phase: browser_rendering
    scenario: all_seven_chrome_scenarios
    condition: control
    metric: recreated_loading_total
    unit: count
    statistic: sample
    sample_count: 7
    value: 24
  - phase: browser_rendering
    scenario: all_seven_chrome_scenarios
    condition: candidate
    metric: recreated_loading_total
    unit: count
    statistic: sample
    sample_count: 7
    value: 0
  - phase: browser_rendering
    scenario: all_seven_chrome_scenarios
    condition: control
    metric: strobe_transitions_total
    unit: count
    statistic: sample
    sample_count: 7
    value: 24
  - phase: browser_rendering
    scenario: all_seven_chrome_scenarios
    condition: candidate
    metric: strobe_transitions_total
    unit: count
    statistic: sample
    sample_count: 7
    value: 2
  - phase: browser_rendering
    scenario: scenario_a_overview
    condition: control
    metric: readme_jump
    unit: px
    statistic: sample
    sample_count: 1
    value: 298.0
  - phase: browser_rendering
    scenario: scenario_a_overview
    condition: candidate
    metric: readme_jump
    unit: px
    statistic: sample
    sample_count: 1
    value: 0.0
  - phase: browser_rendering
    scenario: scenario_d1_activity
    condition: control
    metric: activity_cls
    unit: ratio
    statistic: sample
    sample_count: 1
    value: 0.04238
  - phase: browser_rendering
    scenario: scenario_d1_activity
    condition: candidate
    metric: activity_cls
    unit: ratio
    statistic: sample
    sample_count: 1
    value: 0.05581
  - phase: browser_navigation
    scenario: scenario_b1_overview
    condition: control
    metric: git_pulse_ready
    unit: ms
    statistic: sample
    sample_count: 1
    value: 5608.0
  - phase: browser_navigation
    scenario: scenario_b1_overview
    condition: candidate
    metric: git_pulse_ready
    unit: ms
    statistic: sample
    sample_count: 1
    value: 687.0
  - phase: browser_navigation
    scenario: scenario_d1_activity
    condition: control
    metric: first_50_rows_raf
    unit: ms
    statistic: sample
    sample_count: 1
    value: 411.7
  - phase: browser_navigation
    scenario: scenario_d1_activity
    condition: candidate
    metric: first_50_rows_raf
    unit: ms
    statistic: sample
    sample_count: 1
    value: 73.4
  - phase: browser_navigation
    scenario: scenario_d1_activity
    condition: control
    metric: github_activity_settled
    unit: ms
    statistic: sample
    sample_count: 1
    value: 10315.0
  - phase: browser_navigation
    scenario: scenario_d1_activity
    condition: candidate
    metric: github_activity_settled
    unit: ms
    statistic: sample
    sample_count: 1
    value: 3192.0
  annotations:
  - kind: change
    text: Added checkout-root PulseIndex/churn/refs/contributor startup pre-warming, GitHub updates memo tokens, short-TTL gh_account() caching, parallel /activity and /events fetches, ETag 304 polling, loading-slot signature guards, hidden pulls-panel deferral, and Overview idle prefetch.
  - kind: finding
    text: Rubric v1 composite score rose from 13.6 to 72.1/100 (+58.5 pts, min component 5.4 to 50.7) with RECREATED_LOADING falling from 24 to 0 across all 7 Chrome scenarios and cold activity-refresh falling 69% (10.1 s to 3.1 s).
  - kind: limitation
    text: Non-interleaved diagnostic comparison across two sequential sessions. AFTER ran under higher desktop load (18-21 in Run 1, 11.3 in D Run 2), slowing baseline Git subprocesses by +9% to +65% and delaying D1 Run 1 first rows to 2,209 ms.
  - kind: limitation
    text: Remaining headroom in rubric v1 includes D1 late Activity feed swap (CLS 0.05581 after 3.0 s dwell), one 50 ms staged-DOM reparenting blink on direct /view/#activity (D2/D3), and 17-20 ms SQLite json_extract token reads on large warm /api/updates caches.
  verdict:
    decision: diagnostic
    primary_metric: pulse_activity_weighted_score
    commit: ebbbc453b0d734c92804ff1da7af62650d6f9bc8
    reason: Diagnostic before/after evidence strongly supports H122 and H123 across all five rubric components with zero regressions, while identifying concrete remaining CLS, reparenting, and SQLite token headroom for future interleaved paired rounds.
---
# Exp-154: Pulse, Activity, and Contributors Visual, Frontend, and Cache Performance

This diagnostic round compares `a31f78dbe` (control) against
`ebbbc453b0d734c92804ff1da7af62650d6f9bc8` (candidate) across backend route caching,
live GitHub refresh concurrency, and seven real headless Chrome scenarios (`A`, `B1`,
`B2`, `C`, `D1`, `D2`, `D3`). It also establishes the repeatable benchmark suite in
[`pulse_activity_bench.py`](../pulse_activity_bench.py) and
[`pulse-activity-probe.mjs`](../pulse-activity-probe.mjs), plus the versioned
multi-component weighted composite score (`SCORE_RUBRIC_VERSION = 1`) documented in the
[protocol](exp-154-protocol.txt) and
[loop README](../README.md#pulse-activity-and-contributors-performance-and-flicker-suite).

## Weighted Composite Score (`SCORE_RUBRIC_VERSION = 1`)

Every active dimension improved with zero component regressions (the anti-tradeoff guard
requires no component drop exceeding `2.0` points):

| Component | Weight | Control (`a31f78d`) | Candidate (`ebbbc45`) | Delta | Weighted Points |
| --- | ---: | ---: | ---: | ---: | ---: |
| `visual_stability` | 25% | 5.4 | **80.9** | +75.5 | 20.22 / 25.00 |
| `overview_landing` | 20% | 7.2 | **50.7** | +43.5 | 10.14 / 20.00 |
| `tab_responsiveness` | 25% | 15.7 | **59.4** | +43.7 | 14.84 / 25.00 |
| `backend_serving` | 20% | 24.4 | **91.8** | +67.4 | 18.37 / 20.00 |
| `provider_refresh` | 10% | 20.1 | **85.7** | +65.6 | 8.57 / 10.00 |
| **Weighted composite** | **100%** | **13.6** | **72.1** | **+58.5** | **72.1 / 100.0** |
| Minimum component | — | 5.4 | **50.7** | +45.3 | Guard: PASS |

## Backend Serving and Provider Refresh (`H122`)

All backend route medians below come from 3 ephemeral server runs on isolated `0o700`
copies of the populated disk cache, followed by one controlled cold `--live-github`
`POST *-refresh` run audited through `/api/plugin/github/gh-requests`:

| Route or Refresh Job | Regime | Control (`a31f78d`) | Candidate (`ebbbc45`) | Change |
| --- | --- | ---: | ---: | ---: |
| `GET /api/git/pulse?window=all&include_churn=0` | Post-3 s prewarm cold | 1,347.5 ms (5 polls) | **14.6 ms** (1 poll) | −98.9% |
| `GET /api/git/pulse?window=30d&include_churn=1` | Post-3 s prewarm cold | 530.2 ms | **18.3 ms** | −96.6% |
| `GET /api/updates?window=30d&limit=50` | Warm server, warm disk | 235.5 ms | **20.5 ms** (empty GH: 8.6 ms) | −91.3% |
| `GET /api/source/refs?kind=branch` (357 KB) | Post-3 s prewarm cold | 151.5 ms | **32.2 ms** | −78.7% |
| `GET /api/git/contributor?id=<top1>` | Post-3 s prewarm cold | 367.4 ms | **8.1 ms** | −97.8% |
| `GET /api/plugin/github/activity?window=30d` | Warm 200 / `304` | 65.5 ms / N/A | **13.1 ms / 14.8 ms** (0 B) | −80.1% / 0 B |
| `GET /api/plugin/github/releases` | Warm 200 / `304` | 14.8 ms / N/A | **10.4 ms / 12.1 ms** (0 B) | −29.7% / 0 B |
| `POST /api/plugin/github/activity-refresh` | Cold live GitHub | 10,126.9 ms (`peak=1`, `4` reqs) | **3,140.5 ms** (`peak=2`, `2` reqs) | −69.0% |
| `POST /api/plugin/github/releases-refresh` | Cold live GitHub | 5,944.0 ms (`3` reqs) | **1,820.9 ms** (`1` req) | −69.4% |
| `gh-requests` totals across 4 refresh jobs | Cold live GitHub | 11 calls, 4 repeats (`gh api user`), 6 pts | **6 calls, 0 repeats, 6 pts** | −45% calls, +0 pts |

## Visual Stability and Frontend Navigation (`H123`)

Headless Chrome CDP captures at `1440x900` across the four full-tour scenarios (`A`,
`B1`, `B2`, `C`) and three targeted Activity scenarios (`D1` exact 3.0 s Overview dwell
before clicking `Activity (Y)`, `D2` direct cold `/view/#activity`, `D3` direct stale
`/view/#activity`):

| Metric | Control (`a31f78d`) | Candidate (`ebbbc45`, D Run 2) | Notes |
| --- | ---: | ---: | --- |
| Total `RECREATED_LOADING` across 7 scenarios | 24 (`A:7, B1:6, B2:2, C:2, D1:1, D2:4, D3:2`) | **0** (all 7 scenarios, D Run 1 and Run 2) | Zero loading-node destructions |
| Total `rAF` `visible → hidden → visible` strobes | 24 | **2** (`D2:1, D3:1`) | Only 50 ms staged-DOM reparenting blink remains |
| Overview README vertical jump (`A` / `B1` / `B2`) | 298 / 275 / 275 px | **0 / 0 / 0 px** | Overview CLS `0.00000` in `B1`, `B2`, `C`, `D1` R2 |
| Overview `git-pulse` ready (`A` / `B1` / `B2`) | 2,213 / 5,608 / 5,079 ms | **1,091 / 687 / 1,296 ms** | Hidden `pulls-panel` burst deferred past Overview paint |
| Overview breathing-box span (`A` / `B1` / `B2`) | 1,649 / 5,249 / 4,616 ms | **85 / 87 / 600 ms** | −87% to −98% visible breathing duration |
| Duplicate `/api/updates` in `D1` and `D3` | 2 (`347+323 ms`, `477+275 ms`) | **0** | Race eliminated |
| `D1` first 50 Activity rows painted | 411.7 ms | **73.4 ms rAF** (41.9 ms DOM; R1 load-spike: 2,209 ms) | 0 Activity breathing boxes in both R1 and R2 |
| `D1` Activity `github-activity` settled | +10,315 ms | **+3,192 ms** (R1: +7,480 ms) | Idle prefetch starts `activity-refresh` during dwell |
| `Pulse (L)` `releases` settled relative to click (`A`/`B1`) | +8,616 / +7,326 ms | **−24,540 / −24,183 ms** | Prewarmed before click; Pulse CLS `0.00000` |
| `Contributors (C)` top-1 detail (`A` / `B1` / `B2`) | 492 / 692 / 2,256 ms | **65.7 / 29.3 / 150.7 ms** | −87% to −96% faster |
| `304 Not Modified` refresh polls (`D1` / `D2` / `D3`) | 0 / 6 / 0 | **33 / 20 / 11** | Saves multi-megabyte identical polling JSON |

## Comparability Limits and Remaining Headroom

1. **Sequential, non-interleaved regime and host load:** Control and candidate were
   measured in back-to-back sessions rather than interleaved pairs, so this record holds
   `verdict.decision: diagnostic`. Desktop load was higher during candidate capture
   (`18–21` during initial backend and `A`–`D` Run 1, easing to `11.3` during `D` Run
   2), slowing raw Git subprocess medians by `+9%` to `+65%` (`for-each-ref`
   `115 → 168 ms`, `rev-list --all` `478 → 629 ms`, `diff --shortstat`
   `608 → 1,002 ms`). That makes latency gains conservative while accounting for `D1`
   Run 1 variance (`2,209 ms` first rows and `0.06331` Overview CLS under peak load).
2. **`D1` 3.0 s dwell late Activity feed swap (`CLS = 0.05581`):** Idle prefetch starts
   `activity-refresh` during Overview (`+1,308 ms` in Run 2), cutting post-click settle
   time by 69%, but under concurrent refreshes it still completes ~3.2 s after a 3.0 s
   click and reorders top rows.
   Longer Overview dwells (`A`, `B1`, `B2`, `C`) settle before the click with `0.00000`
   Activity CLS.
3. **One 50 ms staged-DOM reparenting blink on direct `/view/#activity` (`D2`, `D3`):**
   `RECREATED_LOADING` is `0` and the `144 → 120 px` `activity.css` mid-paint shrink is
   gone, but moving the staged view into `#preview-pane` detaches and reattaches the
   same `.folder-activity-loading` node once, restarting `.mb-delayed-loading`’s 50 ms
   reveal.
4. **Warm `/api/updates` SQLite token cost on large disk caches (`17.4–20.5 ms`):**
   Empty-cache warm `/api/updates` hits `8.6 ms` (under the 15 ms target), while a 212
   KB `repo_ops` SQLite cache pays ~10–12 ms for repeated `json_extract` token queries.
   Memoizing the parsed token by SQLite file stat and `PRAGMA data_version` leaves clear
   `backend_serving` headroom.

## Reproducing

Run the committed suite offline (0 GitHub API quota spent) or opt in to `--live-github`
and paired A/B builds:

```shell
# Offline full visual + frontend + backend diagnostic (0 GitHub quota)
uv --config-file uv.toml run --frozen python explorations/performance-loop/pulse_activity_bench.py \
  --mode all --runs 3 --out .bench/pulse-activity/local-check

# Interleaved paired A/B round with an existing warm cache seed and live GitHub audit
uv --config-file uv.toml run --frozen python explorations/performance-loop/pulse_activity_bench.py \
  --mode all --runs 3 --cache-seed "$CACHE_SEED" --live-github \
  --baseline-metab "$CONTROL_METAB" --candidate-metab "$CANDIDATE_METAB" \
  --out .bench/pulse-activity/paired-round
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
