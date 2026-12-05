# Fresh Three-Build CLI Qualification

Status: prospective design staged; final candidate identity and independent launch
review are pending. No observations belong to this campaign yet.
[identity-stage.json](identity-stage.json) deliberately contains no held candidate. A
staged identity cannot admit data or authorize launch.

This is a new fixed campaign, `cli-0170-statistical-qualification-001`, with no
observations reused from run 47470705044 or exp-152. The completed run remains
descriptive because its predeclared control minimum failed. Its result is not extended,
topped up, or reclassified. Its observed effects do not determine this campaign's sample
count, margins, or stopping rule. Exp-152's historical release hold remains unchanged; a
fresh result requires a separate ordinary release review and an explicit disposition of
that hold.

## Questions and Scope

The release question is whether the final candidate CLI 0.17.0 differs materially from
published CLI 0.16.0 on this workload. The diagnostic question is whether it differs
from the earlier passing CLI 0.17.0 build. All three run together so historical host
differences cannot substitute for a contemporary comparison.

| Role | Exact source commit |
| --- | --- |
| `published` | `86902f246ac4d6b2ca93155d17d38fd1f3d42bb6` |
| `earlier` | `3de43c92c72bdee07e7ae52a1a3a46b286cb5790` |
| `held` | Final main commit, tree and wheel awaiting prospective identity freeze |

[config.cjs](config.cjs) defines the numerical constants and
[schedule.json](schedule.json) fixes all allocations. The runner pins the published PyPI
wheel, both candidate wheel hashes, dependency locks, stock capture source, Python,
Node, uv, headed Chrome product/revision/V8, and public corpus recipe before
observations. The runner role key `held` denotes this newly frozen final candidate, not
the previously measured `9a462db` wheel. [identities.cjs](identities.cjs) verifies all
three supplied wheel digests and commit/tree mappings, the candidate against the locally
refreshed main reference, and a retained candidate build receipt. Identity freeze alone
is not launch approval. The parent workflow must independently authenticate the build
provenance, verify current main, prove the exact teardown repair with stock
capture/record smoke evidence, and freeze its full tool/source manifest before launch.
It retains those identities in every shard. The analyzer verifies exact source and wheel
agreement across shards. Dependency or corpus substitutions are integrity failures, not
an opportunity to choose a cleaner run.

The stock startup observer's `interaction_p95_ms` and Navigation Timing `ttfb_ms` are
the only confirmatory endpoints. No new input timing, native frame clock, late-input
selection, or phase model enters either endpoint. Capture-level p95 describes that
capture's stock observation window; the estimand below is a mean of capture-level log
ratios, not a pooled event p95 or a population p95 for users.

## Fixed Allocation and Experimental Units

Eight fixed host shards each run 16 triplets and four held/held control pairs. Every arm
gets a fresh server, origin and browser profile; a triplet's three arms share its host,
public corpus, runtime recipe and predeclared warm-up. Arms are sequential within a
shard. Different shards may execute concurrently. A fresh process does not imply an
empty OS cache; the comparison targets the runner's declared warm-up/cache regime.

A triplet is one independent experimental unit, supplying paired log ratios for held
versus published and held versus earlier. Its shared held arm creates correlation
between those two contrasts. It does not create an additional replicate. Individual
inputs, frames, resources, catalog entries and repeated navigations are never sample
units. Same-build controls are separate units and are never pooled into treatment
effects or used to replace refused units.

The fixed total is 128 triplets plus 32 control pairs, or 448 captures. There are 56
captures per host. The six triplet permutations occur 21 or 22 times overall; each build
occupies each chronological position five or six times per host. Control pairs have two
`x,y` and two `y,x` orders per host, with both labels running identical held wheel
bytes. Controls are randomly interspersed among triplets.

[schedule.cjs](schedule.cjs) uses a preregistered SHA-256 pseudorandom stream and
unbiased Fisher–Yates shuffle. Its seed, algorithm and complete allocation are public
before observations. No order is selected by observed timing. Schedule SHA-256:
`31e750686e2bfc3eea7deb0c7f882db119912b990f8f5eddfceaee46d4a9a4d4`.

## Estimation and Decision Labels

For metric `m`, reference `r`, host `h` and usable triplet `i`, define
`d_hi = log(m_held / m_r)`. Estimate the arithmetic mean of each host's `d_hi`, then
average the eight host means with equal weight. Its exponent is the geometric mean
ratio. This fixed-host estimand prevents a host with fewer refusals from silently
receiving greater weight. It applies to these eight host allocations, not all CPU
models, platforms, workloads or future hosts.

For within-host sample variance `s_h²` and count `n_h`, use `v_h = s_h² / (64 n_h)`,
`SE = sqrt(sum(v_h))`, and Welch–Satterthwaite degrees of freedom
`(sum(v_h))² / sum(v_h² / (n_h - 1))`. Construct a two-sided Student interval for the
equal-host mean and exponentiate its endpoints. Pair contrasts must be independent
conditional on host, with finite variance and an adequate mean approximation; this
assumption is not guaranteed by process freshness. Random order reduces systematic
period bias but cannot prove absence of interference or drift.

The four confirmatory contrasts are the two metrics against each of the two references.
Each gets a 98.75% two-sided interval, giving nominal simultaneous 95% coverage by
Bonferroni, regardless of their correlation. Welch/Student coverage is approximate. Do
not count the shared held observation twice when estimating one contrast's variance.
[NIST paired intervals](https://itl.nist.gov/div898/handbook/prc/section3/prc312.htm)
and
[Bonferroni intervals](https://www.itl.nist.gov/div898/handbook/prc/section4/prc473.htm)
describe the component methods.

The practical margin is the historical 1.3-fold tolerance, made symmetric on the log
scale: `[1 / 1.3, 1.3]`, or approximately `[0.76923, 1.30]`. This is a reciprocal factor
margin, not the arithmetic interval `[0.70, 1.30]`. It is chosen before this campaign
and is not enlarged to fit its variance. Report these separate labels for each contrast;
more than one can apply:

| Label | Required interval position |
| --- | --- |
| Detectably slower or faster | Entirely above or below 1 |
| Meaningfully slower | Lower bound strictly above 1.3 |
| Meaningfully faster | Upper bound strictly below 1 / 1.3 |
| Within the practical margin | Both bounds strictly inside the practical interval |
| Material slowdown excluded | Upper bound strictly below 1.3 |
| Inconclusive direction | Interval includes 1 |

A small, precisely estimated slowdown can be statistically detectable and within the
practical margin. Failure to detect a difference is never equivalence. Boundary equality
does not meet the stricter claim. A zero-variance rounded endpoint receives no
confirmatory label. An admitted zero metric is retained, but prevents log-scale
inference for that endpoint; it is not dropped or replaced with an arbitrary offset.

Report every host's count, estimate and variance, held-first versus held-later means,
and all leave-one-host-out estimates. These are sensitivity descriptions, not extra
confirmatory tests or grounds to choose a favorable subset. Host-specific uncertainty is
not evidence of equality. Opposing host patterns limit any portable interpretation.

## Sample Size, Pilot and Precision

The five complete exp-152 pairs 2–6 had interaction log-ratio sample SD
`0.7049859636051145` and first-byte log-ratio SD `0.36810041961822604`.
[pilot-context.json](pilot-context.json) retains their values and source file hashes.
The older same-build browser diagnostic is variance context only. None of its captures
joins this campaign's sample. These small pilots do not provide a reliable upper bound
on future variance, and they contain no direct earlier-versus-held comparison.

Use a conservative planning log SD of 0.75, slightly above the larger observed SD.
[planning.cjs](planning.cjs) derives the table below with the finite Student critical
value and a normal mean approximation. Detection assumes a true 1.3 ratio and tests
against 1; equivalence assumes a true ratio of exactly 1. Both use the four-contrast
adjustment. Values are per contrast, not the probability that every contrast succeeds.

| Usable paired contrasts | Approximate detection power | Approximate equivalence power | Multiplicative interval half-width |
| ---: | ---: | ---: | ---: |
| 128 | 92.2% | 84.5% | 1.183 |
| 120 | 90.2% | 80.4% | 1.190 |
| 112 | 87.7% | 75.4% | 1.197 |
| 104 | 84.7% | 69.3% | 1.206 |
| 96 | 81.0% | 62.0% | 1.216 |

About 6% loss of paired contrasts retains approximately 80% individual equivalence power
under that model; 10–15% loss does not. Larger variance, unequal retention or dependence
can reduce it further. The planning output also shows SD 1.0 sensitivity. Power is not
recomputed from the observed effect to justify a conclusion. Report achieved intervals
and usable counts; inconclusive results are an allowed outcome.

The minimum for a confirmatory label is 96 usable paired contrasts overall and 12 in
every host. This floor prevents an arbitrarily small successful subset from deciding the
result; it does not promise 80% equivalence power. No sample expansion follows a wide
interval. A later experiment requires a new prospective protocol and retains this
result, including an inconclusive one.

## Refusals, Attrition and Hard Failures

Apply the unchanged stock capture and recording validators without inspecting effect
estimates. Retain every scheduled slot, raw output, ledger row, exit code, nonce and
reason, including unmatched successful arms. Safe technical refusals continue to the
next scheduled unit. Identity, corpus, process-cleanup or isolation failure stops that
shard and marks all its remaining slots `not-run`. Bounded profile-directory removal
retries may occur only after browser termination, outside the measured window. An
unresolved directory-removal error remains a capture refusal even if raw output exists;
it may continue only when the runner proves process/isolation cleanup. Raw existence
never authorizes salvage. No replacement, rerun, rescheduling to another host, outlier
removal, optional extension or significance-dependent stop is allowed. Operational time
limits are fixed by the runner before launch.

The stock recorder can append a valid row and exit 1 because a hard budget failed. Such
an arm remains admitted: `hard_gate_failed: true`, `record_exit: 1`, matching raw and
ledger identity. Its bad performance remains in the contrasts. Missing/invalid rows
cannot be admitted. Every hard-gate failure remains visible with its exact stock
recorder output and ledger row. Any admitted `held` hard miss, including a same-build
control, blocks this fresh qualification regardless of the statistical intervals.
Published and earlier-reference hard misses remain admitted, enter their paired
estimates, and are reported separately. They do not become candidate failures or
permission to waive a candidate gate. This candidate-only rule follows the repository
release comparison, which allows a published control to miss a newer budget. It applies
prospectively here and does not rewrite the completed campaign protocol.

Use an available held/published pair even if the earlier arm failed, and analogously for
held/earlier. This prospective pairwise rule keeps an unrelated refusal from discarding
an observed comparison. Use the same admitted pair set for both primary metrics. Report
denominators by role, host, scheduled position and failure reason. All not-run slots
count as unavailable, not as passes.

Suppress confirmatory labels if any role's unavailable fraction among triplet slots
exceeds 15%, or the largest role difference exceeds 10 percentage points, or a shard has
an integrity refusal. These fixed operational checks expose substantial selection risk;
they do not prove that lesser missingness is random. Intervals otherwise concern valid
captures and require technical missingness to be ignorable conditional on host and
position. Trusted-input mismatches can be timing-related. Therefore even balanced
attrition does not establish unconditional performance or reliability equivalence;
publication must describe the causes and retain this qualification. A reduced sample
does not silently become an intention-to-treat result.

For the held/held controls, retain pseudo-role log ratios and chronological second/first
ratios separately. Require at least 24 usable controls overall and at least two per
host. Report 97.5% pseudo-role intervals for the two metrics. A nondegenerate interval
excluding zero suppresses confirmatory treatment labels as an assay warning. It is a
conservative brake, not evidence that a treatment difference is absent. Failure to find
such a signal does not validate the assay or prove control equivalence. Control
observations do not alter sample size, treatment estimates or margins. An admitted zero
in a same-build control is retained with its unit identity and suppresses all
confirmatory labels; it is not silently removed to fit the log model.

Per-arm observer group count, retained sample count, trusted input count, exact
controlled input count when available, startup window duration and input span are
diagnostic outputs. They do not add endpoints or authorize population-based exclusions.
Other stock timings, hard budgets and native attribution remain visible and descriptive.
No threshold or denominator is selected from their observed association with p95.

## Data Contract and Reproduction

[analyze.cjs](analyze.cjs) consumes eight `campaign.json` files, including stopped
shards. Each has schema `cli-0170-statistical-qualification-campaign/v1`,
`experiment_id`, `shard_id`, schedule hash, frozen identity digest, `integrity_ok`,
exact role identities and `host_identity.runner_id` identifying its unique host
allocation. All schedule units and slots appear in order. Slots are one-based, and arm
IDs are `<unit-id>-s<slot>`. An allocation that stops during setup retains its actual
partial identity and an explicit `missing-host-identity` analysis refusal. It suppresses
all confirmatory labels; expected Chrome or dependency values must never be presented as
observed.

An arm carries `role`, `status` (`admitted`, `refused`, or `not-run`), `capture_exit`,
`record_exit`, `hard_gate_failed`, nonce, relative `raw_path`, stock `ledger_row` and a
refusal reason when unavailable. A usable arm requires a matching unique nonce, exact
source/wheel identity and agreement of the primary raw/ledger metric values. The
optional `controlled_input_count` must be the driver's actual count, not copied from the
observer. The CLI loads raw files below the shard archive directory, computes their
exact byte SHA-256, and checks a producer digest when present. It also reads each
admitted arm's `record_stdout_path` and `record_stderr_path`; neither paths nor symlinks
may escape the archive. Its pure `analyzeCampaigns` entry point requires the frozen
identities plus the same JSON as `arm.raw`, its authenticated `raw_sha256`, and
`record_output` strings. This pure entry point does not independently authenticate its
caller. The stock ledger experiment ID must match this fresh campaign.
[interface.json](interface.json) defines the runner and collector contract.

Host software and corpus recipe/visible counts must match across shards. CPU model,
logical CPU count, kernel, OS image and allocation ID are retained per host. A physical
corpus fingerprint must be stable within its shard; it is not compared across newly
generated hosted filesystems. Exact identity validation belongs to the runner as well as
this analyzer; a matching self-reported field is not independent authentication.

```shell
node schedule.cjs --check
node --test analysis.test.cjs identities.test.cjs
node verify.cjs
node planning.cjs
node planning.cjs --simulate
node analyze.cjs frozen-identities.json h01/campaign.json h02/campaign.json h03/campaign.json h04/campaign.json h05/campaign.json h06/campaign.json h07/campaign.json h08/campaign.json
```

Retain input artifact digests and the analyzer's stdout byte for byte. The analysis
reads captures and prints JSON; it never launches a browser or changes measurements.
[statistics.cjs](statistics.cjs) implements the distribution functions and interval
arithmetic. Tests cover analytic Student distributions, known quantiles, unit counts,
position balance, partial failure, zero metrics, hard-budget misses, identity corruption
and same-build warnings. Synthetic coverage simulations check the numerical
implementation under their declared models; they do not demonstrate that hosted noise
follows those models.

## Prospective Status and Ordinary Review

The report separates statistical evidence from candidate hard-budget compliance:

- `statistical_status` is `withheld` if any confirmatory contrast is inadmissible;
  otherwise it is `meaningful-slowdown-detected` if an adjusted lower bound exceeds the
  margin, `all-four-within-margin` if all four adjusted intervals lie strictly inside
  the reciprocal margin, or `inconclusive`. The original per-contrast direction,
  equivalence and slowdown-exclusion labels remain visible.
- `candidate_hard_gate` is `failed`, `passed-admitted-captures`, or `not-observed`. A
  pass among admitted captures is not a claim about missing captures. Both reference
  roles' hard misses are listed independently.
- `fresh_qualification.status` first reports a candidate hard-gate block, then an
  evidence refusal, meaningful slowdown, or inconclusive result. Only all four intervals
  within the margin with no candidate hard miss produces
  `within-margin-pending-ordinary-review`.

Every report retains all admitted stock ledger rows, raw paths and digests, recorder
output, paired primary values, all unavailable slots, and observer population
diagnostics. These let ordinary review inspect full stock metrics and pair crossings
without treating the two statistical endpoints as the complete release gate. The earlier
reference remains diagnostic for release review; it nevertheless stays in the same
predeclared four-contrast family and conservative all-four status above.

The report always sets `release_qualification: false` and
`ordinary_release_review.status: pending`. Exact-final-candidate `make verify` and CI,
installed-wheel backend comparisons, full browser budgets and ordinary paired-metric
review, and an explicit disposition of the historical hold remain separate requirements.
A candidate altered by subsequent binary, treemap, dependency or packaging changes
requires a new exact identity and appropriate fresh qualification; this protocol cannot
silently substitute a new wheel after observations begin.

## Identity Freeze and Launch Boundary

The design and allocation can be reviewed while product changes finish. The identity
stage is intentionally unready; no placeholder commit or wheel is accepted as measured
provenance. The separate freeze is create-only and must happen before any campaign
observation. Supply a candidate JSON object with exactly `commit`, `tree`, and
`wheel_sha256`, plus a retained build receipt whose `candidate_commit`,
`candidate_tree`, and `wheel_sha256` agree. Run:

```shell
node identities.cjs REPO refs/remotes/origin/main CANDIDATE.json PUBLISHED.whl EARLIER.whl HELD.whl BUILD-RECEIPT.json
node identities.cjs --check
node verify.cjs --require-identities
```

The command reads local Git objects and wheel bytes; it neither fetches nor builds. Its
output binds the inputs and build receipt but cannot authenticate the receipt's truth.
The parent workflow owns current remote-main readback, independent build verification,
the exact cleanup smoke, complete launch-manifest freeze and launch decision. Even a
valid `frozen-identities.json` states `launch_ready: false` and
`release_authorized: false`. Never remove these brakes merely to satisfy a launcher. The
launcher must apply its separately reviewed checks. Changing a frozen identity or any
protocol input requires a newly reviewed prospective freeze; no campaign observations
may precede that freeze.

The only final release review is the user's. This protocol contains no tags, signing,
notarization, publishing step or automatic release decision.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
