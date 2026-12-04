# CLI 0.17.0 Browser Attribution Protocol

Status: prepared for review, under `mb-guj3`. No campaign has been launched.
This diagnostic cannot admit a release or replace experiment 152’s hold.

## Questions and Predictions

| Hypothesis | Discriminating observation | What would not establish it |
| --- | --- | --- |
| Candidate adds server work | More worker CPU, visited rows, copied bytes, or shell phase work at comparable scan coverage, in both A/B orders, beyond the observed same-wheel variation | A larger wall interval alone |
| Contention delays otherwise similar work | Similar work and CPU, but larger executor queue, worker wall minus CPU, or worker-return-to-resume intervals; the difference contracts on the settled server | Calling all non-CPU time runner noise; the product can cause contention |
| Input arrives in a different frame phase | Native input/processing intervals are similar, while the verified browser endpoint falls in a later presentation interval; same-wheel captures can show this too | Subtracting processing from rounded Event Timing duration and calling the residual exact paint time |
| Observer selection changes the reported percentile | The shipped observer-selected result changes while the fixed trusted-input population does not, with every selected event and cutoff reconstructed | Assuming a 16 to 32 ms result is rounding alone |
| Candidate adds browser work | Candidate-specific script, layout, or paint work overlaps the independently verified native interval in both orders, with corresponding exact-duration change | A callback merely occurring somewhere in the capture |

The 54-request HTTP trace found nearly identical navigation CPU per visited entry in
both products. That is shared work, and the depth-zero API request follows the shell
response. Optimizing it would not explain initial shell TTFB without further evidence.
Experiment 144’s same-wheel exact p95 moved from 17.126 to 28.449 ms, mostly after
processing; its approximately 16 ms tie was p90. Rounding alone cannot explain that
exact p95 change.

## Frozen Conditions

Use the existing experiment 152 wheels and matching 45 locked runtime dependencies.
The campaign reuses the successful active-attribution launcher’s installed-byte
validation and PEP 503 distribution-name normalization before measuring.
No builds, dependency changes, browser downloads, or corpus construction belong to this
diagnostic. Preserve operational logs and leave `METABROWSER_REQUEST_LOG` unset.

| Role | Source | Wheel SHA-256 |
| --- | --- | --- |
| Control | `86902f246ac4d6b2ca93155d17d38fd1f3d42bb6` | `4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795` |
| Candidate, candidate-a, candidate-b | `9a462dbf8d2407302185bd78c51c0beaaee5361c` | `a2e1b3950fb723445c38e95b30d4f0a5cd80c80be9780d7d2a0fc0ba3cb380ec` |

Reuse public project-10: shape 2, 393,892 files and 38,271 directories, outside a real
Git checkout. Preserve its stock synthetic `.git/HEAD` with exactly
`ref: refs/heads/main` and a final newline; refuse other Git contents or ancestors.
Retain and compare the existing corpus fingerprint before and after the campaign.
Do not scan the corpus during timing.
Use Linux x86-64, Python 3.13.14, the same Node runtime, headed Chrome under Xvfb, and
the 1600 by 1040 viewport in every arm.

Exp-152 records Chrome **158.0.8127.88** in `host.txt`. Its reduced user agent does not
record the full browser revision.
Require that build, obtain `Browser.getVersion` in the capability capture, and freeze
that full revision across all arms.
Historical revision equality beyond the archived build number cannot be verified.
The inherited exp-144 hook’s .36 calibration is not evidence for .88.

## First Fixed Experiment

Run eight fresh-server arms in the following order on one runner.
A/A uses the same candidate environment and wheel, with labels alone differing.

| Arm | Block | Comparison | Role |
| --- | --- | --- | --- |
| 1 | 1 | A/B | Control |
| 2 | 1 | A/B | Candidate |
| 3 | 1 | A/A | Candidate-a |
| 4 | 1 | A/A | Candidate-b |
| 5 | 2 | A/A | Candidate-b |
| 6 | 2 | A/A | Candidate-a |
| 7 | 2 | A/B | Candidate |
| 8 | 2 | A/B | Control |

Each arm has two captures on its server:

1. **Startup:** navigate immediately after the original `/api/routes` readiness check,
   using the original capture’s startup timing and trusted 3-pixel sentinel pulse.
   Preserve the original profile snapshot and all raw inputs.
   The first 24 trusted click receipts form a separately reported fixed population.
   Do not extend the active walk or replace an arm if fewer inputs are available.
2. **Settled:** after startup capture closes, require successful complete coverage, then
   open a fresh Chrome profile against the same server.
   The derived driver extends its post-index settle from one to five seconds when
   `DIAGNOSTIC_REGIME=settled`, while continuing the same pulse.
   Receipt ordinals 5 through 20 form the fixed 16-input population.
   This is an explicitly different diagnostic window, never a stock release record.

This gives 16 browser captures, one synthetic capability capture, no adaptive timing
retries, and no extra product traffic during the startup window.
Use the original quiet predicate before each fresh-server arm: at most 24 checks, five
seconds apart, one-minute load below 1.1. Retain every check.
Exhaustion stops before that arm; a missing capture stays missing.
Timing crossings never trigger replacement.

Expected measurement time is roughly 5 to 8 minutes after installed environments and
corpus are ready, plus up to 16 minutes of bounded quiet waits.
This is an estimate, not an admission timeout.
Per-capture timeout remains 180 seconds.
Raw trace limits remain the inherited 64 MiB and 250,000 events; overflow or protocol
data loss refuses endpoint attribution and is retained.
Sixteen full traces are bounded at 1 GiB.

Classify startup inputs from recorded provider coverage and the existing progress
requests: incomplete on both sides is active; complete on both sides is settled;
transition or insufficient evidence is unknown.
For cross-version work comparisons, show actual rows visited and CPU per row; compare
nearest coverage within 10%, and report unmatched samples rather than retrying them.
This descriptive matching must not replace the preregistered fixed input populations.
A settled browser has a warm server but a fresh browser cache; startup-versus-settled is
therefore not a pure single-variable causal intervention.

## Retention and Joining

`prepare.cjs` checks `inputs.json` and derives isolated copies of the exact exp-152
capture/probe plus exp-144’s trace hook.
Product files and old evidence stay unchanged.

- `.network.json` retains navigation `requestStart`, `responseStart`, `responseEnd`,
  Server-Timing, bounded resource timings, and explicit scalar CDP request/response
  fields. It does not retain CDP initiator stacks or arbitrary event objects.
- `server/browser_probe.py` derives the existing shell/worker probe in memory.
  It records ASGI enter/header/body/end, worker queue/start/end/thread CPU/resume,
  coordinator spans, and existing provider work/coverage.
  A bounded numeric response header joins the request to CDP without changing its URL.
  First body means ASGI send, not network delivery.
  Raw-body content is not copied.
- `.frame-trace.json` and `.trace.jsonl` retain raw bounded Event Timing callbacks,
  delivery versus drain, trusted click receipts, top frame and sentinel node IDs, native
  processing and endpoint markers, and the two clock-alignment marks.
  There is no added rAF sampling loop and no physical scanout claim.
- Run `inputs/observer-replay.py` on the final ZIP to reconstruct the shipped
  observer-selected count and p50/p95/maximum with the exact snapshot boundary.
  Run `replay_receipts.py` on every capture to join all trusted receipts independently
  of the observer threshold.
  A missing, duplicate, or ambiguous native join refuses that population.
  Keep endpoint fallback flags and processing-marker disagreements.
- Report full distributions and the fixed populations separately from the original
  observer-selected p95. Exp-152’s admitted profiles had 64 to 69 observed gestures and
  66 to 70 trusted inputs; its p95 selected the fourth-slowest observed gesture.

Browser and server timestamps are different clocks.
Use the response ID for identity, compare durations within their own clocks, and retain
epoch/monotonic anchors and network wall time with their uncertainty.
Do not subtract unrelated absolute clocks.
The server wrapper does not measure socket arrival before ASGI, so the remaining
navigation interval is not automatically network time or runner noise.
Provider `lock_wait_ns=0` on the snapshot path does not prove that path waited for no
locks.

## Executable Preparation and Capability Gate

Use task-specific scratch variables and existing uv environments.
The external volume is absent locally; only these small files and static mock checks are
prepared here. The capability and campaign commands below are for the reviewed Linux
runner setup.

```shell
node .bench/cli-0170-browser-hypotheses/prepare.cjs
node .bench/cli-0170-browser-hypotheses/smoke.cjs
node .bench/cli-0170-browser-hypotheses/smoke_campaign.cjs
uv run --no-project --offline --python "$support/candidate-env/bin/python" \
  python .bench/cli-0170-browser-hypotheses/smoke_replay.py

xvfb-run -a -s '-screen 0 1920x1200x24' node \
  .bench/cli-0170-browser-hypotheses/capability.cjs \
  "$(command -v google-chrome)" "$evidence/capability.json"
uv run --no-project --offline --python "$support/candidate-env/bin/python" \
  python .bench/cli-0170-browser-hypotheses/replay_receipts.py "$evidence/capability"
node .bench/cli-0170-browser-hypotheses/capability-check.cjs "$evidence/capability"
```

The capability emits a full browser receipt and must demonstrate 12 unique trusted click
joins, aligned clocks, verified processing and explicit native endpoints, including a
native event below the observer threshold.
Failure stops before any product arm.
Freeze the returned revision as `DIAGNOSTIC_CHROME_REVISION`. Do not replace the browser
with the old .36 build or reinterpret its trace schema.

The sequential [campaign launcher](campaign.cjs) performs the capability gate,
installed-byte and dependency validation, initial corpus fingerprint, fixed captures,
both replay analyses, request correlation, and final fingerprint.
It consumes the existing support layout and never installs or builds.
Run it on the prepared runner:

```shell
node .bench/cli-0170-browser-hypotheses/campaign.cjs \
  --support "$support" --output "$evidence/browser-hypotheses" \
  --chrome "$(command -v google-chrome)"
```

Use Node 24.18.0. The supplied browser must be the verified .88 executable; the launcher
does not select or download a fallback.
Require fresh output.
Exact argv, environment and support contracts are in
[launch-contract.json](launch-contract.json).
Both initial and final corpus fingerprints run outside measured windows.
Capture or attribution refusal stops the campaign and preserves partial evidence; it
never replaces a product observation.
The capability also retains bounded Chrome stderr and actual process exit/signal
evidence. No hosted workflow is included here.

## Only If the First Experiment Leaves Contention Unresolved

Preregister a separate candidate-only paired intervention.
In a settled, already painted browser, dispatch the same fixed pulses with and without
one controlled depth-zero navigation request; invert order in the second pair.
Reuse the same URL, DOM, wheel, input schedule, and request collector.
Require the retained work receipt to prove that the request actually performed the
intended scan rather than hitting the settled memo.
If it hits the memo, this intervention did not test scan contention: stop, rather than
quietly invalidating a cache or injecting repeated requests.

A later active-scan overlap intervention may use a diagnostic-only latch around the
existing worker’s entry/release, but it needs a separate reviewed protocol.
A latch changes interleaving and might deadlock behind the GIL or a lock; moving or
freezing the scanner changes coverage.
Do not add such a scheduler hook to this first run.
Injecting traffic before the initial shell response would be a separate experiment and
would not be described as a reproduction of exp-152’s request order.

Tracing, the extra observer and receipt listener, scalar network events, the response
header, and server clock calls can perturb the timings.
The A/A pairs estimate variation under this instrumentation, not its absolute overhead.
They are not proof that a candidate effect is absent, nor a license to subtract an
overhead estimate. If instrumented and stock behavior disagree, the next experiment is a
separately registered trace-on/trace-off comparison, not a gate waiver.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
