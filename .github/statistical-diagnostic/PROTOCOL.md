# Fixed Three-Build Browser Diagnostic

Status: prepared for review; not launched by this bundle’s author.
The existing exp-152 release hold remains unchanged.
This is a separate statistical diagnostic, using the stock browser measurements rather
than substituting a trace-derived metric for qualification.

This readiness revision corrects setup admission after run 47470053997 stopped before
sampling. The pinned uv build reports a platform annotation after its semantic version;
[tool-readiness.cjs](tool-readiness.cjs) checks that version and retains the complete
stdout, stderr, exit status, and check receipt, including refusals.
The schedule, measurement driver, stock capture, and analysis are unchanged.

## Frozen Schedule and Products

[schedule.json](schedule.json) is copied byte for byte from the independently reviewed
statistical analysis bundle.
Its SHA-256 is enforced by [campaign.cjs](campaign.cjs).
It fixes eight independent host allocations, each with sixteen ordered triplets and four
held-build control pairs.
Across the campaign there are 128 triplets, 32 control pairs, and 448 scheduled
captures. [smoke.cjs](smoke.cjs) pins those counts, unique arm IDs, and control-label
balance. Order is frozen before execution and never adapted to results.

The roles are `published`, `earlier`, and `held`. [pins.json](pins.json) records their
exact source commits, trees, wheel digests, browser identity, software versions, and
machinery digests. Each triplet contains one observation of each role; its held
observation is shared between the two comparisons.
Control pairs install the same held wheel twice, with predeclared `x` and `y` labels.
Individual clicks and the shared observation are not additional independent units.

The three wheels were independently authenticated in setup-only run 47468653478,
artifact 15910701883. [setup.sh](setup.sh) checks the immutable artifact’s run, source
head, ZIP digest, and each known wheel digest.
It extracts only explicitly named members.
The matrix does not rebuild them.
Dependency installation uses the same committed locks; the public project corpus uses
the original generator and its full locked Python and npm installations.

## Capture Conditions

The exact exp-152 post-profile-only derivative of `capture-browser.js` and its timing
finalizer are retained in [inputs](inputs).
They are unchanged. No native trace, source-clock observer, input phase offset, extra
active page listener, or different interaction population is introduced.
The original stock `run.py`, probe, budgets, corpus generator, and dependency locks are
hash-checked before and after captures.

Each host has one installed runtime environment.
Every arm reinstalls only its pinned Metabrowser wheel with dependencies unchanged,
checks requirements, and lets stock `serve` and `record` attest the installed artifact.
A fresh server, port, Chrome process, and browser profile are used for each arm.
The stock headed viewport and trusted input behavior are preserved.
A separate blank-page preflight verifies the exact Chrome product, revision, and V8
version before any measured arm.

The original load admission uses at most 24 checks spaced five seconds apart, accepting
only a one-minute load below 1.1. The launcher records every attempt.
The initial unrecorded warmup establishes the stock corpus baseline.
Each completed stock record performs its original post-walk traversal; a refused
observation performs that same traversal before another arm can start.
Source and launch-marker identities must remain unchanged within each host.
A final full traversal checks them after all scheduled units.
Fresh hosts have distinct physical files, so their nanosecond-mtime fingerprints are not
compared as if they were one physical tree.
The generator, locks, and visible counts are compared across hosts.

After the post-walk traversal, the outer launcher stops that arm’s owned server group
before the next quiet wait and wheel installation.
This differs from exp-152’s keeping the previous settled server alive until the next
`serve`; it prevents a retired server from reading a wheel while it is replaced and
applies equally to every role.
The stock capture still owns its original browser-profile cleanup.
An error there remains a technical refusal, even if raw output exists.
The outer helper preserves all completed evidence and terminates remaining owned
processes before proceeding.

## Refusals and Integrity

Every scheduled unit and slot appears in `campaign.json`, including slots never run.
The arm schema retains its fixed ID, role, chronological slot, control label, nonce, raw
path, capture and recorder exits, admitted ledger row, and refusal reason.
Status is `admitted`, `refused`, or `not-run`.

A stock recorder exit of one with its unique valid ledger row is a retained hard-budget
miss. It remains admitted statistical evidence with `hard_gate_failed: true`; removing
slow observations would bias the comparison.
Other exits or missing ledger rows are not silently treated as hard misses.
The independently frozen analyzer determines the statistical interpretation and retains
hard misses explicitly.

After a technical refusal, cleanup and corpus continuity must succeed before the next
distinct scheduled arm runs, including the remaining arms of that triplet.
No arm is repeated or replaced.
Identity or corpus contamination, or failure to stop an owned process group, stops the
shard and marks `integrity_ok: false`. An error deleting a temporary Chrome profile is
instead a technical capture refusal: the next scheduled arm may proceed only after the
outer helper proves that the owned process group is gone and the stock corpus traversal
still matches. All remaining slots retain explicit not-run reasons.
The finalizer also creates the full roster when setup fails before capture.

Host identity records CPU model, logical CPU count, kernel, runner image, architecture,
Node, uv, Python, Chrome, locks, capture and launcher hashes, generator, and visible
counts. CPU and operating-system differences remain visible host strata.
The analysis bundle owns software compatibility, attrition criteria, interval
construction, and the requirement to wait for all eight fixed shards.
This launcher computes no running statistical verdicts.

## Hosted Entry Point and Evidence

Stage this directory at `.github/statistical-diagnostic/`, and stage
[cli-0170-statistical.yml](cli-0170-statistical.yml) at the same-named workflow path.
The workflow declares the original branch trigger and its readiness-only continuation.
The matrix disables fail-fast so one stopped shard cannot cancel the others.
Each host runs:

```sh
bash .github/statistical-diagnostic/setup.sh
bash .github/statistical-diagnostic/run-hosted.sh
```

The underlying launcher takes:

```sh
node campaign.cjs --support SUPPORT --output NEW_OUTPUT \
  --chrome CHROME --shard h01
```

`SHARD_ID`, `RUNNER_TEMP`, and standard GitHub runner identity variables are required by
the hosted wrappers.
They set task-specific temporary, uv, and Cargo paths.
`GH_TOKEN` is scoped to the setup step and removed immediately after authenticating the
wheel download. No GitHub token reaches timed captures.
The workflow has read-only repository and Actions permissions, no publishing step, and
no release action.

The job and capture-step timeouts are fixed in the workflow.
Quiet admission can make the planned 56 captures per host take substantially longer than
their browser windows; expect roughly 45–90 minutes per host, with a conservative
operational ceiling.
A timeout preserves partial evidence and does not authorize replacement observations.

Each artifact includes the complete frozen driver, source and wheel receipts, host
identity, corpus recipe/counts, full raw attempts, post-profile navigation timings,
stock ledger rows, readiness records, load checks, install/swap logs, cleanup receipts,
server logs, operation journal, and campaign roster.
Both hashing and upload run after success or failure.
Evidence contains no transient browser profiles, dependency caches, or build-generated
hidden files. The parent process authenticates all eight artifacts and runs the
separately frozen analyzer once, after every shard has stopped.

[smoke.json](smoke.json) records local mocks.
They exercise scheduling, refusal representation, hard-miss retention, exact identities,
nonce uniqueness, cleanup ownership, and stopped-shard finalization.
They do not substitute for the hosted captures or the release gate.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
