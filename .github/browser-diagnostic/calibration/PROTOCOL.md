# Synthetic Post-Move Phase Calibration

Status: executable preparation and local mocks only.
No browser was launched during preparation.
This is a separate calibration, with no product, benchmark corpus, candidate contrast,
or release decision.
The preceding campaign remains incomplete.

## Observed Failure to Dephase

[Run 47455875992](https://github.com/jlevy/metabrowser/actions/runs/47455875992),
artifact `15903934401`, retained four analyzed arms.
Its fifth capture wrote raw profile, cadence, and trace evidence before
profile-directory cleanup raised `ENOTEMPTY`; the planned campaign stopped without a
replacement. The artifact digest and consumed member hashes are in
[observed-sequence.json](observed-sequence.json).

The swept candidate arm’s native click phases remained concentrated.
The exploratory [replay](explore-sequence.cjs) separates the command group’s outer start
from native mousemove processing and native click start:

| Point | Circular resultant |
| --- | --- |
| Outer dispatch start, using the retained Node/page bridge | 0.237 |
| Native mousemove processing | 0.993 |
| Native click start | 0.965 |

A value near one indicates concentration at one phase.
The two clock-bridge offsets agree within 0.064 ms, with half-brackets below 0.383 ms.
The varied waits were followed by approximately 1.52–17.33 ms from outer dispatch to
native mousemove processing.
Pointerdown then began 0.49–2.88 ms after move processing; click began 0.57–1.51 ms
after pointerdown. Every sample is retained in the replay output.

The frozen driver awaits `mouseMoved`, then sends and awaits `mousePressed`, then sends
and awaits `mouseReleased`. This makes the awaited move the leading explanation for the
phase reset. The existing evidence does not contain individual CDP acknowledgements, so
it cannot prove the exact acknowledgement boundary or compositor mechanism.
This is post hoc evidence, not a successful phase intervention or a candidate-work
finding.

Reproduce the exploratory result without a browser:

```shell
node explore-sequence.cjs PATH_TO_AUTHENTICATED_ARTIFACT_MEMBERS
```

## Fixed Calibration

[run.cjs](run.cjs) collects two independent fresh headed Chrome captures in fixed order:
`stock`, then `dephased`. Each has the same synthetic page and exactly seventeen trusted
clicks on the original sentinel.
Browser revision, viewport, Node, Python, frame trace, native receipt replay, and
instrumentation dependencies are pinned.
Neither capture loads Metabrowser or any benchmark corpus.

Both use a common absolute schedule for mouse-move invocation.
The first and last targets are four seconds apart.
This common scheduler is intentionally distinct from the qualification harness’s
acknowledgement-paced loop.
It prevents a varying post-move wait from accumulating a different requested mean
spacing. No scheduling change in this calibration becomes a qualification change.

The stock condition retains the original sequential move, press, release command order.
The dephased condition keeps that order and inserts the fixed offset from
[sequence.cjs](sequence.cjs) after the move acknowledgement, before press.
Its first and last offsets are zero.
Only the post-move offset differs between conditions.
Every command invocation and promise-resolution/resume bracket is retained, together
with targets, actual timer waits, native receipts, processing stages, and endpoints.
These driver brackets are not kernel send/receive timestamps.

A common synthetic animation supplies native frame-calibration evidence before the
counted inputs. It stops before the input sequence, followed by a settling wait.
Both conditions start with the same initialized sentinel state so the first click
changes its background color.
There is no continuous animation or animation-frame sampling during the counted
sequence. The native frame clock is fitted only from that preceding evidence and
validated against the input-window presentations by the existing phase model.

## Admission and Stop Conditions

The phase basis is the unique native sentinel `click` start, selected independently of
latency. The maximum native event remains a separate descriptive latency value.
The fixed count includes every trusted click, independently of observer selection.

[analyze.cjs](analyze.cjs) requires the existing frame-fit reliability criteria,
complete native-click processing evidence, and bounded command-clock bridges.
Stock click phases must be concentrated; the dephased clicks must occupy every phase
quartile with multiple samples and reduce concentration by the predeclared amount.
The measured mean native-click spacing must also agree within the declared tolerance.
Nominal equal deadlines alone do not establish equal realized spacing or successful
dephasing.

The exact evidence criteria are encoded in `compare`. A failed frame fit, incomplete
receipt population, insufficient phase spread, or unequal realized mean spacing refuses
the inference. A badly missed target stops collection rather than sending catch-up
inputs. There are no adaptive offsets, replacement observations, or repeated attempts.
Collection stops after the two fixed captures even if calibration succeeds.
A product comparison would require a separately reviewed protocol accounting for the
scheduler difference.

## Cleanup and Comparability

Capture files and a separate collected receipt are written before process cleanup.
Chrome runs in an owned process group.
Cleanup terminates that group with bounded TERM/KILL handling and records its outcome
separately. Unique scratch profiles are retained for external job cleanup; capture
cleanup never recursively deletes a directory that a Chrome child might still be
writing. Thus profile removal cannot overwrite the capture’s outcome or erase its
completed evidence.

An operational failure stops the sequence.
If the failed process already wrote a collected receipt, the runner still preserves and
replays that capture before stopping; it does not replace it.
A live Chrome group blocks continuation to the next capture.

This experiment can demonstrate control of native click phase on this synthetic fixture
and test whether the offset survives the awaited move.
It cannot establish the same behavior under an active inventory walk, explain every
release-gate crossing, or clear the exp-152 hold.
The absolute scheduler, synthetic animation prelude, and inserted wait all limit direct
latency comparison with the stock harness.
Latency is descriptive here.

## Execution and Local Checks

The parent diagnostic files listed in [dependencies.json](dependencies.json) are
required beside this directory.
They remain unchanged.
Python uses only the standard library via an existing uv-managed interpreter; no package
environment, wheel, or corpus build is needed.
Supply the same pinned browser and task-specific scratch environment variables.

```shell
node calibration/smoke.cjs
node calibration/run.cjs --chrome "$DIAG_CHROME" --python "$DIAG_PYTHON" --output "$DIAG_EVIDENCE"
```

Expected capture time is tens of seconds plus browser startup and native replay.
Each child command has a bounded timeout.
[smoke.json](smoke.json) records local syntax, count/scheduling, command-order, cleanup,
and inference-refusal checks.
It is synthetic evidence and does not certify browser capability or successful phase
control.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
