# Preregistered Late-Input Phase Sweep

Status: executable diagnostic preparation, before campaign observations.
This protocol does not alter the exp-152 gate or provide a release waiver.
Its owner is `mb-guj3`.

## Question and Prior Evidence

Does the late interaction difference between the exact control and candidate depend on
the phase at which the acknowledgement-paced input stream reaches Chrome’s frame
schedule, or does a candidate-associated cost persist across phases?

Verified browser run
[47443952084](https://github.com/jlevy/metabrowser/actions/runs/47443952084), artifact
`15898539041`, retained candidate full-window exact p95 above control in both A/B
orders. The first fixed input population was nearly tied.
Late inputs repeatedly arrived roughly one frame beyond the nominal pulse interval.
Consecutive two-frame endpoints appeared in both versions.
These tail observations motivated this experiment and are exploratory; they do not
establish the cause.
One candidate p95 overlapped the final root tally, while another began after it
completed.

Same-wheel A/A variation in that run and exp-144 prevents treating an isolated
percentile movement as added candidate work.
The new experiment crosses version with input cadence instead of repeating the full
qualification or selecting a favorable old window.

## Fixed Inputs and Schedule

[Provenance](provenance.json), [the launcher](campaign.cjs), and the copied installation
validator pin the exact wheel bytes, dependency set, source identities, Chrome product,
full Chrome revision, V8 version, Python, and Node.
The candidate is the exact `0.17.0.dev316+9a462db` build used in exp-152; the control is
published `0.16.0`. The verified source run and artifact hashes are retained in
provenance.

Corpus reconstruction across hosted runners is verified by the exact generator source
commit and tree, generator and lock/configuration hashes, pinned installation recipe,
and structural counts.
[corpus.cjs](corpus.cjs) verifies those source hashes against both the actual generator
checkout and setup’s retained input-hash receipt.
The launcher requires the pinned checkout identity and an unchanged tracked
generator/source scope.
Hosted setup also retains the independent standard visible-file/directory count and
compares it with the authenticated preceding run.
These checks establish the same generation recipe and measured shape, not the same
physical tree or a content-byte identity claim for every installed file.

The historical fingerprint and launch marker in provenance identify only the earlier
runner’s filesystem.
The full fingerprint includes per-entry nanosecond mtimes; the cheap launch marker also
includes device/inode identities.
They cannot qualify or reject a reconstructed tree on another runner.
Run [47454775653](https://github.com/jlevy/metabrowser/actions/runs/47454775653) stopped
at this erroneous cross-run comparison before capability capture or any product arm; it
contains no product observation.

The current campaign establishes its own full fingerprint and launch marker before
capability capture. Every arm carries that exact baseline fingerprint in its capture
context and verifies the cheap root marker immediately before server launch.
The final full fingerprint and launch marker must equal the current baseline.
Historical values never override a same-run mismatch.
The cheap marker does not detect a mutation confined below the root; the final full
fingerprint covers that case.
No full-tree traversal is added between arms because it would change metadata-cache
state.
Transient mutations that are fully restored are not independently proven absent by
this scheme.

The [launch contract](launch-contract.json) fixes two reversed blocks.
Each block contains all four version/cadence cells.
Every cell receives a fresh server, private state, fresh headed Chrome, the original
viewport, and the same current-run public corpus.
Existing load admission, loopback scope, operational logging, request joins, trace caps,
receipt semantics, and failure handling remain in force.
`METABROWSER_REQUEST_LOG` is unset.

The only deliberate workload difference between cells is the wait sequence in
[cadence.cjs](cadence.cjs).
Startup uses the original acknowledgement-paced sentinel clicks.
The existing index-completion poll records its request, header, and body times and
response request ID. A common page mark anchors completion.
At the next pulse, the controller starts the fixed late population on the same sentinel
node. An in-flight startup click retains its startup classification.

Both conditions have seventeen late clicks and sixteen waits totaling four seconds.
Stock uses the original constant wait.
Swept repeats the frozen balanced cycle from `SWEEP_MS`; each deviation is small and the
cycle preserves the nominal mean.
Its delay residues and cumulative offsets cover frame phases under two limiting
acknowledgement models.
Neither model substitutes for observed phase spread.

Actual receipt spacing includes dispatch acknowledgements and scheduling, so it need not
have the same mean. Every dispatch bracket, requested wait, realized wait, trusted
receipt timestamp, and native selected event is retained.
There is no additional boundary click after the fixed late population.
The original observer-delivery wait remains before removal of the sentinel.

## Anchors and Populations

The existing post-completion wait and client-quiescence poll run while the late pulse
continues. A second common page mark records that poll’s success and state.
The snapshot waits for both quiescence and completion of the fixed late count.
No new progress request, tree request, or animation-frame loop is introduced.

[analyze.cjs](analyze.cjs) retains three late views without choosing among them after
observing latency:

- The complete fixed late population, with every gesture and native constituent event.
- The first four late receipts, preserving an early tail close to the original
  post-completion interval.
  Their count is fixed even if scheduling changes their span.
- Native sentinel clicks within the first second of the completion mark, with their
  actual count. This elapsed-time view is descriptive and cannot replace either fixed
  population.

The complete population’s p95 is its maximum under the stock percentile convention.
Report the complete distribution, median, p90, maximum, processing validity, and
endpoint types. The early population is too small for a stable tail quantile.
Keep native receipts independent of observer selection; retain the observer’s exact
existing replay and its selected denominator separately.
The extended-window shipped metric is diagnostic only.

Phase and elapsed-time membership use the unique native `click` start, selected by event
type before consulting any duration.
The click triggers the sentinel paint.
Native maximum-event latency remains the responsiveness measure; retain its start and
phase, the earliest constituent event start, and every constituent event separately.
Changing which event has maximum duration cannot change phase membership or the
elapsed-time population.

The final browser `depth=0` root tally joins its server record through the response ID.
Its complete navigation coverage is required.
Retain browser request/response times, server execution and body boundaries, worker
queue/run/resume, CPU, query work, and each late input’s overlap.
Server/page epoch conversion is approximate; browser network and native input
comparisons use the aligned monotonic trace clock.
Completion and client quiet are anchors, not assertions that no future callback can
execute.

## Phase and Render Evidence

Fit an inferred frame period from pre-completion native `AnimationFrame` sequence IDs
joined to their `AnimationFrame::Presentation` timestamps.
Late endpoints do not train the fit.
[phaseModel](analyze.cjs) declares the minimum calibration population and span, period
range, circular concentration, and residual limits.
Validate the fitted lattice against late presentations before calculating native-click
phases.
Retain fit diagnostics and native frame IDs even when attribution is unavailable.

[summarize.cjs](summarize.cjs) requires a reliable fit in both matched cells, broad
actual swept phase coverage, and a declared reduction in input-phase concentration from
stock before admitting a cadence contrast as a test of phase locking.
A circular resultant near one means concentrated phases; near zero means dispersed
phases. The numerical criteria are administrative evidence requirements in the analyzer,
not performance thresholds.
No fit or spread failure causes a replacement capture.

Presentation-derived phase is inferred, not measured hardware vsync.
Legacy JSON traces do not establish an endpoint-to-compositor flow or physical scanout.
A different frame source, inadequate calibration, or unstable presentation lattice
blocks that inference.

Retain selected input, handling, and post-handling stages, native presentation counts,
and clipped `FunctionCall`, `UpdateLayoutTree`, `Layout`, `PrePaint`, and `Paint` spans.
Union nested spans by category rather than adding them twice.
Report work across both individual endpoints and the complete late observation window,
its elapsed duration, and the settled DOM summary.
The complete window starts at the first late native click and ends at the fixed
`LATE_AFTER_CLICK_MS` offset after the last late native click.
Frame-fit validation uses the same fixed ending.
Neither boundary depends on which event has maximum latency; the retained profile must
cover the complete window.
Crossed comparisons expose render-work deltas.
These are wall spans and can include unrelated work; they are not CPU samples or
compositor attribution.

## Predictions and Decision

| Observation | Supported interpretation | Remaining limit |
| --- | --- | --- |
| Swept input phases spread, two-frame clusters disperse, and candidate/control latency differences shrink without added handling or render work | Input/frame alignment contributes to the observed tail | Does not establish that every exp-152 crossing is runner noise or clear its gate |
| Candidate difference persists in both orders and cadences, with greater candidate work at corresponding phases | Added candidate work becomes a concrete next investigation | Two observations per cell do not localize the responsible code or justify a speculative fix |
| Candidate difference persists after handling, with similar retained renderer work | A downstream frame/compositor difference remains plausible | This trace cannot prove physical presentation causality or absence of unretained work |
| Delay follows final-tally queue/run/resume or server non-CPU wall time in both versions | Contention remains a supported association | Cadence is the intervention; server contention is not experimentally isolated |
| Swept inputs remain clustered, or native frame fit fails | Cadence comparison is retained, but phase-specific inference is unavailable | Do not reinterpret nominal delays as realized phase or rerun until a desired result appears |

Analyze all crossed contrasts and both fixed late populations.
Retain both counterbalanced blocks even when they disagree.
Before-intervention navigation and first-byte data are negative controls: this cadence
change occurs after them and cannot fix their latency.
No automated output clears the release hold.
A measured cause, any resulting fix, and the original qualification or explicit evidence
disposition remain separate work.

## Perturbation and Readiness

The common instrumentation adds bounded Node timestamp bookkeeping, two page marks, and
a longer late capture.
Those marks execute in the renderer and may perturb nearby inputs; their brackets are
retained. The same marks and native trace configuration run in every cell.
The intervention can change acknowledgement timing and therefore actual traffic spacing;
both are measured. It does not change application state or add tree requests.
The later part of the full population extends beyond the original tail, which is why the
fixed early population is declared separately.

Local checks cover source hashes and preparation anchors, generated syntax, controller
races and cleanup, exact counts and balanced waits, native receipt/observer separation,
network joins, frame-model refusal, realized-phase refusal, outcome-independent click
membership, crossed summaries, and current-run corpus mutation refusal.
A tiny filesystem smoke checks the distinct full-hash and cheap-marker semantics without
building the public benchmark corpus.
They are synthetic checks, not a local browser result.
Hosted native capability capture must pass on the pinned browser before any product
observation. The launcher performs no dependency installation, corpus generation, hosted
submission, or publication.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
