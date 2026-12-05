# Hosted native foreground experiment

Status: prospective, diagnostic only, not launched. This package tests whether actual
AppKit foreground state explains the retained minified Source opening delay. It does not
qualify a release or change either the native WebKit gate or the held CLI exp-152.

## Frozen comparison

The parent is the authenticated source-phase commit
`20e70029e5efcc9772da54c9f4a6079fe7b09a86`, with tree
`d110e9d2168f1070d82da8eb507f6226dcce218c`. Its product runtime and the exact existing
page observer remain unchanged. `manifest.json` pins their bytes and the hosted-only
harness delta. This is a development runtime, not a signed app or published CLI.

`contract.mjs` fixes one unscored warm-up per condition and six consecutive measured
pairs. Pair orders alternate BA, AB, BA, AB, BA, AB; the warm-up order is AB. A is
`stock`, B is `confirmed`. Every capture is a fresh WebKit driver process and a fresh
nonpersistent website data store. The stock minified 2 MiB fixture, one shared server,
viewport, page observer, opening, scroll and footprint capture remain the same. There is
no Chrome capture, alternative decoding, input replay or new corpus.

Both conditions make the ordinary measurement `NSWindow` key and order it front. A
requests `NSApplication.activate()`. B requests the public but deprecated
`NSApplication.activate(ignoringOtherApps: true)` exactly once. Both then allow the same
fixed one second of main-run-loop settling before navigation. There are no activation
retries, polling loops, additional asset warm-ups or unequal waits.

Apple documents that an activation request is not proof of actual activation and that
activation may lag the call. See the API documentation for
[activate()](https://developer.apple.com/documentation/appkit/nsapplication/activate())
and
[activate(ignoringOtherApps:)](https://developer.apple.com/documentation/appkit/nsapplication/activate(ignoringotherapps:)).
The deprecated call is confined to this disposable hosted diagnostic. It is not a
proposed product behavior. This experiment never uses the drive host's overridden
key/main-window properties or private activation methods.

## Admission and retained evidence

Before navigation and at completion, native receipts record the actual active state from
`NSApplication` and `NSRunningApplication`, key/main/visible/occlusion state of the
ordinary window, the current driver PID, frontmost application's PID and ownership,
window identity, activation policy, and monotonic timestamp. The stock raw record
retains its web-content PID, footprint and load; there is no cross-clock subtraction.

The same bounded notification observer runs in both arms. App activation/deactivation,
window key changes, occlusion changes, and workspace activation events retain snapshots
until the page probe completes. The buffer cap is in `ForegroundExperiment.swift`.
Overflow refuses the capture. B requires actual active, key, visible and owned
foreground state before navigation and at completion, and no observed loss during
measurement. Failure before navigation emits a retained refusal without opening the
fixture. Post-observation failure retains the complete raw page receipt and metrics.
This establishes sampled state and notification coverage; it cannot prove that no
unobserved state transition happened between notifications.

Both conditions require typed native fields and complete ordered start, activation
request, before-navigation and completion markers. Driver identity remains stable; the
window number must be positive and stable from navigation onward, while its early
pre-order value may be unavailable. Typed deactivation, key-loss and another
application's activation refuse B even if an instantaneous state query still reports
activity. Workspace events retain the activated application's PID separately from the
frontmost query.

A's actual activity is reported without state-based exclusion. If A is already active,
that pair has no demonstrated initial exposure contrast. Such a pair is retained and
reported; it is not replaced or excluded according to timing. The predeclared primary
display includes all valid condition pairs, with an explicit exposure-contrast count.
Only a positively observed other frontmost PID together with inactive app, running app,
ownership and key-window flags establishes stock inactivity. Mixed or unknown stock
state remains visible and never counts as an exposure contrast. Missing or mistyped
native receipt fields refuse that capture; they cannot imply inactivity. Warm-ups are
retained and excluded from paired summaries by schedule alone.

The page must retain the original visible viewport, pixel ratio, frame cadence and
complete, unique selected request/phase receipt. The same stock window occlusion
configuration is required. Capture errors, lock state, missing receipts, observer
overflow and native activity failures are explicit refusals. Optional footprint
inspection failure preserves the page record, but is reported as an incomplete stock
footprint metric. There is no censoring for slow performance or high observed load.

The host must be a standard GitHub-hosted macOS runner with the owned GUI session, Low
Power Mode off and the existing temporary display lease. The existing bounded quiet-load
admission runs before the schedule. Current host load is retained for each capture;
quiet admission does not guarantee later CPU availability. Source identity, the fixed
schedule and hosted guard must pass before any activation. No user device, paid runner
or private corpus is used. No credentials are persisted by checkout.

The stock per-capture timeout and cleanup remain. The wrapper bounds the entire capture
command at 25 minutes, sends termination and retains all completed/partial evidence;
unattempted planned slots are explicit in the summary. There are no replacements,
adaptive restarts, significance-dependent stops or condition-specific retries. Workflow
setup or collection failure leaves an incomplete diagnostic, not a favorable result.

## Reading the outcome

`summary.json` and `diagnostic-verdict.json` retain each condition, every pair and
confirmed-minus-stock differences. The summary reports medians for complete pairs and
the complete count. All stock metrics remain in each raw sample. Additional phase
columns are Resource Timing fetch duration, responseEnd-to-headers continuation, JSON
continuation, composition and renderer assets, escaping and innerHTML, forced layout,
fonts, commit, layout-to-rAF and rAF-to-task. Original response-to-DOM,
response-to-layout, navigation-to-layout and navigation-to-frame intervals stay intact.
Negative responseEnd-to-headers values are legal: headers can resume before body end.

The causal prediction is lower responseEnd-to-headers and rAF-to-task gaps in B when A
lacks actual foreground and B proves it, without an equivalent reduction required in
escaping/innerHTML. This is a prospective directional diagnostic, not a statistical
acceptance threshold. Six serial pairs on one hosted machine provide descriptive
mechanism evidence, not independent-host population inference. Always show every pair,
missingness, actual exposure, and load alongside the medians. Timing improvement without
actual exposure contrast does not establish foreground causation. A confirmed foreground
refusal is inconclusive, not evidence against the hypothesis.

No result changes the native every-pair engine-comparison rule, timer floor or release
status. Chrome is absent to avoid the known installed-browser update drift. A later
Chrome/WebKit qualification needs separately frozen browser identity and its normal
release protocol.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
